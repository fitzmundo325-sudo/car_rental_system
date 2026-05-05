# Car Rental Management System
Flask + MongoDB web application.

## Setup

### 1. Install Dependencies
```bash
pip install -r requirements.txt
```

### 2. Start MongoDB
Make sure MongoDB is running locally on port 27017:
```bash
# macOS (Homebrew)
brew services start mongodb-community

# Ubuntu/Debian
sudo systemctl start mongod

# Windows — start MongoDB service or run:
mongod
```

### 3. Run the App
```bash
python app.py
```
Visit: **http://127.0.0.1:5000**

---

## Features
- **Login / Register** with hashed passwords (bcrypt via Werkzeug)
- **Dashboard** — view all cars, search by name
- **Add Car** — name, status, purpose, drop-off schedule, photo upload
- **Edit Car** — update all fields including photo
- **Delete Car** — confirmation dialog before removal
- **4 Statuses** — Rented (red), Available (green), In Maintainance (yellow), Under Preperation (gray)

## Project Structure
```
car_rental/
├── app.py                  # Flask routes & MongoDB logic
├── requirements.txt
├── static/
│   ├── css/style.css       # Full UI stylesheet
│   ├── js/main.js          # Client-side scripts
│   └── uploads/            # Car photos (auto-created)
└── templates/
    ├── base.html
    ├── login.html
    ├── register.html
    └── dashboard.html      # + Add / Edit / Delete modals
```

## MongoDB Collections
- `car_rental_db.users` — `{ username, password (hashed) }`
- `car_rental_db.cars`  — `{ name, status, purpose, dropdate, droptime_start, droptime_end, photo, created_at }`
