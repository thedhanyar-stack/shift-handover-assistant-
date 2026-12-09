# Shift Handover Assistant

## Project Description
Shift Handover Assistant is a Python-based application designed to help IT support teams manage ticket information during shift changes.

It helps the incoming team understand which tickets need urgent attention, which tickets are close to their SLA deadline, and what actions have already been taken.

## Features
- Load sample support tickets from a CSV file.
- Store and manage ticket information using SQLite.
- Calculate SLA time remaining for each ticket.
- Classify tickets as Breached, At Risk, or On Track.
- Display open tickets based on urgency.
- Generate and save shift handover reports.
- Add notes to tickets for better communication between shifts.

## Technologies Used
- Python
- SQLite
- SQL
- CSV

## Project Files
- `shift_handover.py` – Main Python application.
- `sample_tickets.csv` – Sample ticket data.
- `handover.db` – SQLite database created when the application runs.

## How to Run
1. Install Python.
2. Download or clone this repository.
3. Open the project folder in PyCharm.
4. Run `shift_handover.py`.
5. Use the menu options to load tickets, view ticket urgency, create reports, and add notes.

## Note
This project uses sample ticket data for learning and demonstration purposes. It does not contain real company or customer data.