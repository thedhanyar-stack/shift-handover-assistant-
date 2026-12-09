
"""
Shift Handover Assistant
------------------------
Support teams work in shifts. When a shift ends, the next team must know which
tickets are urgent, which are close to breaking their SLA and what was already
tried. This tool reads support ticket data and creates a ready-to-share
handover report, ordered by urgency.

Tech: Python 3 (standard library only) + SQLite (SQL)
Note: the ticket data is SAMPLE data written to look like a real service desk.
"""

import csv
import sqlite3
from datetime import datetime, timedelta

DB_FILE = "handover.db"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


SLA_HOURS = {"Critical": 4, "High": 8, "Medium": 24, "Low": 72}
PRIORITY_ORDER = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}
OPEN_STATUSES = ("Open", "In Progress")
SHIFT_HOURS = 8


def get_connection():
    """Open the database. Rows can be read by column name, e.g. row['title']."""
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn


def create_table():
    """Create the tickets table the first time the program runs."""
    conn = get_connection()
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS tickets (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            title       TEXT NOT NULL,
            category    TEXT NOT NULL,
            priority    TEXT NOT NULL,
            status      TEXT NOT NULL,
            created_at  TEXT NOT NULL,
            due_at      TEXT NOT NULL,
            resolved_at TEXT,
            note        TEXT
        )
        """
    )
    conn.commit()
    conn.close()


def import_sample_tickets(csv_path):
    """Replace the tickets table with the rows of a CSV file."""
    now = datetime.now()
    conn = get_connection()
    conn.execute("DELETE FROM tickets")
    loaded = 0

    with open(csv_path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["priority"] not in SLA_HOURS:
                print(f"Skipping '{row['title']}': unknown priority '{row['priority']}'")
                continue

            created = now - timedelta(hours=float(row["opened_hours_ago"]))
            due = created + timedelta(hours=SLA_HOURS[row["priority"]])

            resolved = None
            if row["resolved_hours_ago"].strip():
                resolved_time = now - timedelta(hours=float(row["resolved_hours_ago"]))
                resolved = resolved_time.strftime(DATE_FORMAT)

            conn.execute(
                "INSERT INTO tickets (title, category, priority, status, created_at, "
                "due_at, resolved_at, note) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    row["title"], row["category"], row["priority"], row["status"],
                    created.strftime(DATE_FORMAT), due.strftime(DATE_FORMAT),
                    resolved, row["note"].strip(),
                ),
            )
            loaded += 1

    conn.commit()
    conn.close()
    return loaded

def get_open_tickets():
    """Return all tickets that are still open or in progress."""
    conn = get_connection()
    rows = conn.execute(
        """
        SELECT *
        FROM tickets
        WHERE status IN ('Open', 'In Progress')
        """
    ).fetchall()
    conn.close()
    return rows


def hours_left(due_at, now):
    """Hours until the SLA deadline. Negative means the deadline has passed."""
    due = datetime.strptime(due_at, DATE_FORMAT)
    return (due - now).total_seconds() / 3600


def risk_level(ticket, now):
    """Classify a ticket as BREACHED, AT RISK or ON TRACK."""
    remaining = hours_left(ticket["due_at"], now)

    if remaining < 0:
        return "BREACHED"

    total_sla = SLA_HOURS[ticket["priority"]]

    if remaining <= total_sla * 0.25:
        return "AT RISK"

    return "ON TRACK"


def describe_time(ticket, now):
    """Show the remaining SLA time in a readable format."""
    remaining = hours_left(ticket["due_at"], now)

    if remaining < 0:
        return f"{abs(remaining):.1f} hours overdue"

    return f"{remaining:.1f} hours left"


# ---- STEP 4: rank the open tickets by urgency ----
def rank_tickets(tickets, now):
    """Most urgent first: breached, then at risk, then on track."""
    risk_order = {"BREACHED": 0, "AT RISK": 1, "ON TRACK": 2}

    return sorted(
        tickets,
        key=lambda t: (
            risk_order[risk_level(t, now)],
            PRIORITY_ORDER[t["priority"]],
            hours_left(t["due_at"], now),
        ),
    )


def print_ranked(tickets):
    """Show the ranked tickets as a table."""
    now = datetime.now()
    ranked = rank_tickets(tickets, now)

    if not ranked:
        print("No open tickets.")
        return

    print(f"{'#':<4}{'ID':<5}{'Priority':<10}{'Risk':<10}{'Time':<18}Title")
    print("-" * 78)

    for position, t in enumerate(ranked, start=1):
        print(
            f"{position:<4}{t['id']:<5}{t['priority']:<10}{risk_level(t, now):<10}"
            f"{describe_time(t, now):<18}{t['title']}"
        )


def get_recently_resolved(now, hours=SHIFT_HOURS):
    """Tickets resolved or closed during the last shift."""
    cutoff = (now - timedelta(hours=hours)).strftime(DATE_FORMAT)
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM tickets WHERE status IN ('Resolved', 'Closed') "
        "AND resolved_at >= ? ORDER BY resolved_at DESC",
        (cutoff,),
    ).fetchall()
    conn.close()
    return rows


def ticket_lines(ticket, now):
    """Report lines for one ticket."""
    lines = [
        f"  #{ticket['id']} [{ticket['priority']}] {ticket['title']}",
        f"      {ticket['category']} | {ticket['status']} | {describe_time(ticket, now)}",
    ]
    if ticket["note"]:
        lines.append(f"      Note: {ticket['note']}")
    return lines


def build_report(outgoing, incoming):
    """Return the whole handover report as a list of text lines."""
    now = datetime.now()
    groups = {"BREACHED": [], "AT RISK": [], "ON TRACK": []}

    for t in rank_tickets(get_open_tickets(), now):
        groups[risk_level(t, now)].append(t)

    resolved = get_recently_resolved(now)
    open_count = sum(len(g) for g in groups.values())

    lines = [
        "SHIFT HANDOVER REPORT",
        f"Generated : {now.strftime('%Y-%m-%d %H:%M')}",
        f"From      : {outgoing}",
        f"To        : {incoming}",
        "=" * 70,
        f"SUMMARY: {open_count} open | {len(groups['BREACHED'])} SLA breached | "
        f"{len(groups['AT RISK'])} at risk | {len(groups['ON TRACK'])} on track | "
        f"{len(resolved)} resolved this shift",
        "=" * 70,
    ]

    sections = [
        ("1. SLA BREACHED - escalate and update the user first", groups["BREACHED"]),
        ("2. AT RISK - close to breaching, handle next", groups["AT RISK"]),
        ("3. ON TRACK - continue normally", groups["ON TRACK"]),
    ]

    for title, tickets in sections:
        lines.append("")
        lines.append(title)

        if tickets:
            for t in tickets:
                lines.extend(ticket_lines(t, now))
        else:
            lines.append("  None")

    lines.append("")
    lines.append("4. RESOLVED THIS SHIFT")

    if resolved:
        for t in resolved:
            lines.append(f"  #{t['id']} [{t['priority']}] {t['title']} ({t['status']})")
    else:
        lines.append("  None")

    return lines



def save_report(lines):
    """Save the report in a text file named with the date and time."""
    file_name = datetime.now().strftime("handover_%Y%m%d_%H%M.txt")

    with open(file_name, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    return file_name



def add_note(ticket_id, note):
    """Save what was tried or what is pending, so the next shift knows."""
    conn = get_connection()

    cursor = conn.execute(
        "UPDATE tickets SET note = ? WHERE id = ?",
        (note, ticket_id),
    )

    conn.commit()
    changed = cursor.rowcount
    conn.close()

    return changed == 1




def main():
    create_table()

    while True:
        print("\n--- Shift Handover Assistant ---")
        print("1. Load sample tickets (sample_tickets.csv)")
        print("2. Show open tickets by urgency")
        print("3. Create handover report")
        print("4. Add a note to a ticket")
        print("0. Exit")

        choice = input("Choose: ").strip()

        if choice == "1":
            try:
                count = import_sample_tickets("sample_tickets.csv")
                print(f"Loaded {count} tickets.")
            except FileNotFoundError:
                print("sample_tickets.csv not found. Keep it in the same folder as this file.")

        elif choice == "2":
            print_ranked(get_open_tickets())

        elif choice == "3":
            outgoing = input("Outgoing shift / your name: ").strip() or "Outgoing shift"
            incoming = input("Incoming shift: ").strip() or "Incoming shift"

            lines = build_report(outgoing, incoming)
            print("\n" + "\n".join(lines))
            print(f"\nReport saved as {save_report(lines)}")

        elif choice == "4":
            raw_id = input("Ticket id: ").strip()

            if not raw_id.isdigit():
                print("Ticket id must be a number.")
                continue

            note = input("Note: ").strip()

            if add_note(int(raw_id), note):
                print("Note saved.")
            else:
                print("Ticket not found.")

        elif choice == "0":
            print("Goodbye!")
            break

        else:
            print("Invalid choice.")

if __name__ == "__main__":
    main()
