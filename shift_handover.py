"""
Shift Handover Assistant
------------------------
A Python and SQLite application that helps support teams
manage tickets during shift changes.

Features:
- Load sample tickets from CSV
- Calculate SLA deadlines
- Classify ticket urgency
- Rank open tickets
- Generate handover reports
- Add notes to tickets

Note: This project uses sample ticket data.
"""

import csv
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path




DB_FILE = "handover.db"
CSV_FILE = "sample_tickets.csv"

DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

SLA_HOURS = {
    "Critical": 4,
    "High": 8,
    "Medium": 24,
    "Low": 72,
}

PRIORITY_ORDER = {
    "Critical": 0,
    "High": 1,
    "Medium": 2,
    "Low": 3,
}

OPEN_STATUSES = ("Open", "In Progress")
RESOLVED_STATUSES = ("Resolved", "Closed")

REQUIRED_COLUMNS = {
    "title",
    "category",
    "priority",
    "status",
    "opened_hours_ago",
    "resolved_hours_ago",
    "note",
}



def get_connection():
    """Create a connection to the SQLite database."""
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn


def create_table():
    """Create the tickets table if it does not exist."""
    conn = get_connection()

    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                category TEXT NOT NULL,
                priority TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                due_at TEXT NOT NULL,
                resolved_at TEXT,
                note TEXT
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


def validate_number(value, column_name, row_number):
    """Check whether a CSV value is a valid non-negative number."""
    try:
        number = float(value)
    except (ValueError, TypeError):
        raise ValueError(
            f"Row {row_number}: {column_name} must be a number."
        )

    if number < 0 or number == float("inf") or number != number:
        raise ValueError(
            f"Row {row_number}: {column_name} must be a valid non-negative number."
        )

    return number


def import_sample_tickets(csv_path):
    """Validate CSV data and replace existing tickets with sample tickets."""

    now = datetime.now()
    prepared_rows = []

    csv_path = Path(csv_path)

    if not csv_path.is_file():
        raise FileNotFoundError(f"CSV file not found: {csv_path}")

    try:
        with open(
            csv_path,
            "r",
            newline="",
            encoding="utf-8-sig"
        ) as file:

            reader = csv.DictReader(file)

            if not reader.fieldnames:
                raise ValueError("CSV file is empty or has no header.")

            missing_columns = REQUIRED_COLUMNS - set(reader.fieldnames)

            if missing_columns:
                raise ValueError(
                    "Missing CSV columns: "
                    + ", ".join(sorted(missing_columns))
                )

            for row_number, row in enumerate(reader, start=2):

                if None in row:
                    raise ValueError(
                        f"Row {row_number}: too many CSV values."
                    )

                if any(row[column] is None for column in REQUIRED_COLUMNS):
                    raise ValueError(
                        f"Row {row_number}: one or more columns are missing."
                    )

                title = row["title"].strip()
                category = row["category"].strip()
                priority = row["priority"].strip().title()
                status = row["status"].strip().title()
                note = row["note"].strip()

                if not title or not category:
                    raise ValueError(
                        f"Row {row_number}: title and category cannot be empty."
                    )

                if priority not in SLA_HOURS:
                    raise ValueError(
                        f"Row {row_number}: invalid priority '{priority}'."
                    )

                if status not in OPEN_STATUSES + RESOLVED_STATUSES:
                    raise ValueError(
                        f"Row {row_number}: unknown status '{status}'."
                    )

                opened_hours = validate_number(
                    row["opened_hours_ago"],
                    "opened_hours_ago",
                    row_number,
                )

                created = now - timedelta(hours=opened_hours)
                due = created + timedelta(hours=SLA_HOURS[priority])

                resolved = None
                resolved_value = row["resolved_hours_ago"].strip()

                if resolved_value:
                    resolved_hours = validate_number(
                        resolved_value,
                        "resolved_hours_ago",
                        row_number,
                    )

                    resolved_time = now - timedelta(hours=resolved_hours)
                    resolved = resolved_time.strftime(DATE_FORMAT)

                if status in RESOLVED_STATUSES and resolved is None:
                    raise ValueError(
                        f"Row {row_number}: resolved tickets need "
                        "resolved_hours_ago."
                    )

                prepared_rows.append(
                    (
                        title,
                        category,
                        priority,
                        status,
                        created.strftime(DATE_FORMAT),
                        due.strftime(DATE_FORMAT),
                        resolved,
                        note,
                    )
                )

    except csv.Error as error:
        raise ValueError(f"CSV reading error: {error}") from error

    if not prepared_rows:
        raise ValueError("CSV file contains no ticket records.")

    conn = get_connection()

    try:
        with conn:
            conn.execute("DELETE FROM tickets")

            conn.executemany(
                """
                INSERT INTO tickets (
                    title, category, priority, status,
                    created_at, due_at, resolved_at, note
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                prepared_rows,
            )
    finally:
        conn.close()

    return len(prepared_rows)



def get_open_tickets():
    """Return all open and in-progress tickets."""

    conn = get_connection()

    try:
        rows = conn.execute(
            """
            SELECT *
            FROM tickets
            WHERE status IN (?, ?)
            """,
            OPEN_STATUSES,
        ).fetchall()

        return rows
    finally:
        conn.close()




def hours_left(due_at, now):
    """Calculate the hours remaining before the SLA deadline."""

    due = datetime.strptime(due_at, DATE_FORMAT)

    return (due - now).total_seconds() / 3600


def risk_level(ticket, now):
    """Classify a ticket according to its SLA deadline."""

    remaining = hours_left(ticket["due_at"], now)

    if remaining < 0:
        return "BREACHED"

    total_sla = SLA_HOURS[ticket["priority"]]

    if remaining <= total_sla * 0.25:
        return "AT RISK"

    return "ON TRACK"


def describe_time(ticket, now):
    """Return readable SLA time information."""

    remaining = hours_left(ticket["due_at"], now)

    if remaining < 0:
        return f"{abs(remaining):.1f} hours overdue"

    return f"{remaining:.1f} hours left"


# -------------------- TICKET RANKING --------------------

def rank_tickets(tickets, now):
    """Rank tickets from most urgent to least urgent."""

    risk_order = {
        "BREACHED": 0,
        "AT RISK": 1,
        "ON TRACK": 2,
    }

    return sorted(
        tickets,
        key=lambda ticket: (
            risk_order[risk_level(ticket, now)],
            PRIORITY_ORDER[ticket["priority"]],
            hours_left(ticket["due_at"], now),
        ),
    )


def print_ranked(tickets):
    """Display open tickets in urgency order."""

    now = datetime.now()
    ranked = rank_tickets(tickets, now)

    if not ranked:
        print("No open tickets.")
        return

    print(
        f"{'#':<4}{'ID':<6}{'Priority':<11}"
        f"{'Risk':<12}{'Time':<21}Title"
    )
    print("-" * 90)

    for position, ticket in enumerate(ranked, start=1):

        print(
            f"{position:<4}"
            f"{ticket['id']:<6}"
            f"{ticket['priority']:<11}"
            f"{risk_level(ticket, now):<12}"
            f"{describe_time(ticket, now):<21}"
            f"{ticket['title']}"
        )




def get_recently_resolved(now, hours=8):
    """Get tickets resolved during the last shift."""

    cutoff = (now - timedelta(hours=hours)).strftime(DATE_FORMAT)

    conn = get_connection()

    try:
        rows = conn.execute(
            """
            SELECT *
            FROM tickets
            WHERE status IN (?, ?)
            AND resolved_at >= ?
            ORDER BY resolved_at DESC
            """,
            (*RESOLVED_STATUSES, cutoff),
        ).fetchall()

        return rows
    finally:
        conn.close()


def ticket_lines(ticket, now):
    """Create report lines for an open ticket."""

    lines = [
        f"  #{ticket['id']} [{ticket['priority']}] {ticket['title']}",
        (
            f"      {ticket['category']} | "
            f"{ticket['status']} | "
            f"{describe_time(ticket, now)}"
        ),
    ]

    if ticket["note"]:
        lines.append(f"      Note: {ticket['note']}")

    return lines


def build_report(outgoing, incoming):
    """Build the complete shift handover report."""

    now = datetime.now()

    groups = {
        "BREACHED": [],
        "AT RISK": [],
        "ON TRACK": [],
    }

    ranked = rank_tickets(get_open_tickets(), now)

    for ticket in ranked:
        groups[risk_level(ticket, now)].append(ticket)

    resolved = get_recently_resolved(now)

    open_count = sum(len(group) for group in groups.values())

    lines = [
        "SHIFT HANDOVER REPORT",
        f"Generated : {now.strftime('%Y-%m-%d %H:%M')}",
        f"From      : {outgoing}",
        f"To        : {incoming}",
        "=" * 70,
        (
            f"SUMMARY: {open_count} open | "
            f"{len(groups['BREACHED'])} SLA breached | "
            f"{len(groups['AT RISK'])} at risk | "
            f"{len(groups['ON TRACK'])} on track | "
            f"{len(resolved)} resolved this shift"
        ),
        "=" * 70,
    ]

    sections = [
        (
            "1. SLA BREACHED - escalate and update the user first",
            groups["BREACHED"],
        ),
        (
            "2. AT RISK - close to breaching, handle next",
            groups["AT RISK"],
        ),
        (
            "3. ON TRACK - continue normally",
            groups["ON TRACK"],
        ),
    ]

    for title, tickets in sections:

        lines.append("")
        lines.append(title)

        if tickets:
            for ticket in tickets:
                lines.extend(ticket_lines(ticket, now))
        else:
            lines.append("  None")

    lines.append("")
    lines.append("4. RESOLVED THIS SHIFT")

    if resolved:
        for ticket in resolved:
            lines.append(
                f"  #{ticket['id']} [{ticket['priority']}] "
                f"{ticket['title']} ({ticket['status']})"
            )
    else:
        lines.append("  None")

    return lines


def save_report(lines):
    """Save the handover report as a timestamped text file."""

    file_name = datetime.now().strftime(
        "handover_%Y%m%d_%H%M%S.txt"
    )

    with open(file_name, "w", encoding="utf-8") as file:
        file.write("\n".join(lines) + "\n")

    return file_name



def add_note(ticket_id, note):
    """Add or update a note for a ticket."""

    if not note.strip():
        return False

    conn = get_connection()

    try:
        cursor = conn.execute(
            """
            UPDATE tickets
            SET note = ?
            WHERE id = ?
            """,
            (note.strip(), ticket_id),
        )

        conn.commit()

        return cursor.rowcount == 1

    finally:
        conn.close()




def main():
    """Display the application menu."""

    create_table()

    while True:

        print("\n--- Shift Handover Assistant ---")
        print("1. Load sample tickets (sample_tickets.csv)")
        print("2. Show open tickets by urgency")
        print("3. Create handover report")
        print("4. Add a note to a ticket")
        print("0. Exit")

        try:
            choice = input("Choose: ").strip()

            if choice == "1":

                print(
                    "\nWarning: Loading sample tickets will replace "
                    "all existing tickets and their notes."
                )

                confirm = input(
                    "Continue? (y/n): "
                ).strip().lower()

                if confirm != "y":
                    print("Loading cancelled.")
                    continue

                count = import_sample_tickets(CSV_FILE)

                print(f"Loaded {count} tickets successfully.")

            elif choice == "2":

                print_ranked(get_open_tickets())

            elif choice == "3":

                outgoing = (
                    input("Outgoing shift / your name: ").strip()
                    or "Outgoing shift"
                )

                incoming = (
                    input("Incoming shift: ").strip()
                    or "Incoming shift"
                )

                lines = build_report(outgoing, incoming)

                print("\n" + "\n".join(lines))

                report_file = save_report(lines)

                print(f"\nReport saved as {report_file}")

            elif choice == "4":

                raw_id = input("Ticket id: ").strip()

                if not raw_id.isdigit():
                    print("Ticket id must be a positive number.")
                    continue

                note = input("Note: ").strip()

                if add_note(int(raw_id), note):
                    print("Note saved successfully.")
                else:
                    print("Ticket not found or note is empty.")

            elif choice == "0":

                print("Goodbye!")
                break

            else:
                print("Invalid choice. Please try again.")

        except (ValueError, FileNotFoundError, sqlite3.Error, OSError) as error:
            print(f"Error: {error}")

        except EOFError:
            print("\nInput ended. Exiting safely.")
            break

        except KeyboardInterrupt:
            print("\nProgram interrupted. Exiting safely.")
            break


if __name__ == "__main__":
    main()


 
