# Online Voting System

A simple voting management system with admin and voter profiles built using Flask and SQLite.

## Features
- Admin dashboard for election and candidate management
- Voter registration and login
- One vote per voter per election
- Election status tracking: upcoming, active, closed
- Result calculation and display
- Secure password hashing

## Setup
1. Create a Python environment (recommended):
   - `python -m venv venv`
   - `venv\Scripts\activate`
2. Install dependencies:
   - `pip install -r requirements.txt`
3. Run the app:
   - `python app.py`
4. Open `http://127.0.0.1:5000`

## Default admin user
- username: `admin`
- password: `admin123`

## Notes
- The database is stored in `data/voting.db`.
- Admins can create elections and add candidates.
- Voters can register, login, and vote in active elections.
