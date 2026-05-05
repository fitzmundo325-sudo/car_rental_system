from flask import Flask, render_template, request, redirect, url_for, session, jsonify, flash
from pymongo import MongoClient
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from bson.objectid import ObjectId
from datetime import datetime, timedelta
import os

app = Flask(__name__)
app.secret_key = 'car_rental_secret_key_2024'

# MongoDB connection
client = MongoClient('mongodb://localhost:27017/')
db = client['car_rental_db']
users_col = db['users']
cars_col = db['cars']
requests_col = db['requests']

UPLOAD_FOLDER = os.path.join('static', 'uploads')
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

ROLE_OPTIONS = [
    'Admin',
    'Staff',
    'Customer'
]
CAR_MANAGE_ROLES = {'Admin', 'Customer'}


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def login_required(f):
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated


def current_user():
    if 'user_id' not in session:
        return None
    return {
        'id': session['user_id'],
        'username': session.get('username'),
        'role': session.get('role', 'Customer')
    }


def role_required(*roles):
    from functools import wraps
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            if 'user_id' not in session:
                return redirect(url_for('login'))
            if session.get('role', 'Customer') not in roles:
                flash('You do not have permission to access that page.', 'error')
                return redirect(url_for('dashboard'))
            return f(*args, **kwargs)
        return decorated
    return decorator


def can_manage_cars():
    return session.get('role', 'Customer') in CAR_MANAGE_ROLES


def is_account_locked(user):
    locked_until = user.get('locked_until')
    if not locked_until:
        return False
    if datetime.utcnow() >= locked_until:
        users_col.update_one(
            {'_id': user['_id']},
            {'$set': {'failed_attempts': 0}, '$unset': {'locked_until': ''}}
        )
        return False
    return True


# ─── AUTH ROUTES ────────────────────────────────────────────────────────────

@app.route('/')
def index():
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        remember = request.form.get('remember')

        user = users_col.find_one({'username': username})
        if user:
            if is_account_locked(user):
                flash('Your account is locked after multiple failed login attempts. Try again later.', 'error')
                return render_template('login.html')
            if check_password_hash(user['password'], password):
                users_col.update_one(
                    {'_id': user['_id']},
                    {'$set': {'failed_attempts': 0}, '$unset': {'locked_until': ''}}
                )
                session['user_id'] = str(user['_id'])
                session['username'] = user['username']
                session['role'] = user.get('role', 'Customer')
                if remember:
                    session.permanent = True
                return redirect(url_for('dashboard'))
            failed = user.get('failed_attempts', 0) + 1
            update_data = {'failed_attempts': failed}
            if failed >= 5:
                update_data['locked_until'] = datetime.utcnow() + timedelta(minutes=15)
            users_col.update_one({'_id': user['_id']}, {'$set': update_data})
        flash('Invalid username or password.', 'error')
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username  = request.form.get('username', '').strip()
        password  = request.form.get('password', '')
        password2 = request.form.get('password2', '')
        agree     = request.form.get('terms')

        if not agree:
            flash('You must agree to data collection and privacy policy.', 'error')
            return render_template('register.html')
        if password != password2:
            flash('Passwords do not match.', 'error')
            return render_template('register.html')
        if users_col.find_one({'username': username}):
            flash('Username already exists.', 'error')
            return render_template('register.html')

        hashed = generate_password_hash(password)
        users_col.insert_one({
            'username': username,
            'password': hashed,
            'role': 'Customer',
            'created_at': datetime.utcnow(),
            'data_consent': True,
            'failed_attempts': 0
        })
        flash('Account created! Please sign in.', 'success')
        return redirect(url_for('login'))
    return render_template('register.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))


# ─── DASHBOARD ──────────────────────────────────────────────────────────────

@app.route('/dashboard')
@login_required
def dashboard():
    query = request.args.get('q', '').strip()
    filter_q = {'name': {'$regex': query, '$options': 'i'}} if query else {}
    user_role = session.get('role', 'Customer')
    if user_role == 'Customer':
        filter_q['owner_id'] = session['user_id']
    else:
        filter_q['approved'] = True  # Admins see only approved cars
    cars = list(cars_col.find(filter_q).sort('created_at', -1))
    for c in cars:
        c['_id'] = str(c['_id'])
    return render_template(
        'dashboard.html',
        cars=cars,
        query=query,
        can_manage_cars=can_manage_cars(),
        user_role=user_role
    )


@app.route('/browse')
def browse():
    """Public dashboard for guests to view approved cars and send requests"""
    query = request.args.get('q', '').strip()
    filter_q = {'approved': True, 'pending_delete': False}
    if query:
        filter_q['name'] = {'$regex': query, '$options': 'i'}
    
    cars = list(cars_col.find(filter_q).sort('created_at', -1))
    for c in cars:
        c['_id'] = str(c['_id'])
        owner = users_col.find_one({'_id': ObjectId(c.get('owner_id', ''))})
        c['owner_username'] = owner['username'] if owner else 'Unknown'
    
    return render_template('browse.html', cars=cars, query=query)


@app.route('/send_guest_request/<car_id>', methods=['POST'])
def send_guest_request(car_id):
    """Allow guests to send reservation requests without login"""
    car = cars_col.find_one({'_id': ObjectId(car_id)})
    if not car or not car.get('approved', False):
        flash('Car not found or not available.', 'error')
        return redirect(url_for('browse'))
    
    guest_name = request.form.get('guest_name', '').strip()
    guest_email = request.form.get('guest_email', '').strip()
    guest_phone = request.form.get('guest_phone', '').strip()
    message = request.form.get('message', '').strip()
    
    if not guest_name or not guest_email:
        flash('Please provide your name and email.', 'error')
        return redirect(url_for('browse'))
    
    owner_id = car.get('owner_id')
    if not owner_id:
        flash('Car has no owner.', 'error')
        return redirect(url_for('browse'))
    
    requests_col.insert_one({
        'car_id': car_id,
        'owner_id': owner_id,
        'requester_id': None,  # Guest request
        'guest_name': guest_name,
        'guest_email': guest_email,
        'guest_phone': guest_phone,
        'message': message,
        'status': 'Pending',
        'created_at': datetime.utcnow()
    })
    flash('Reservation request sent! The car owner will contact you soon.', 'success')
    return redirect(url_for('browse'))


@app.route('/privacy')
def privacy_policy():
    return render_template('privacy.html')


@app.route('/customers')
@role_required('Admin')
def customers():
    users = list(users_col.find({}, {'password': 0}))
    for u in users:
        u['_id'] = str(u['_id'])
        u['created_at'] = u.get('created_at', 'N/A')
        u['data_consent'] = 'Yes' if u.get('data_consent') else 'No'
    return render_template('customers.html', users=users)


@app.route('/admin_dashboard')
@role_required('Admin')
def admin_dashboard():
    # Pending approvals
    pending_cars = list(cars_col.find({'approved': False, 'pending_delete': False}).sort('created_at', -1))
    for c in pending_cars:
        c['_id'] = str(c['_id'])
        owner = users_col.find_one({'_id': ObjectId(c.get('owner_id', ''))})
        c['owner_username'] = owner['username'] if owner else 'Unknown'

    # Pending deletions
    pending_deletes = list(cars_col.find({'pending_delete': True}).sort('created_at', -1))
    for c in pending_deletes:
        c['_id'] = str(c['_id'])
        owner = users_col.find_one({'_id': ObjectId(c.get('owner_id', ''))})
        c['owner_username'] = owner['username'] if owner else 'Unknown'

    # Approved cars for reservation requests
    approved_cars = list(cars_col.find({'approved': True, 'pending_delete': False}).sort('created_at', -1))
    for c in approved_cars:
        c['_id'] = str(c['_id'])
        owner = users_col.find_one({'_id': ObjectId(c.get('owner_id', ''))})
        c['owner_username'] = owner['username'] if owner else 'Unknown'

    return render_template('admin_dashboard.html', 
                           pending_cars=pending_cars, 
                           pending_deletes=pending_deletes, 
                           approved_cars=approved_cars)


@app.route('/approve_car/<car_id>', methods=['POST'])
@role_required('Admin')
def approve_car(car_id):
    cars_col.update_one({'_id': ObjectId(car_id)}, {'$set': {'approved': True}})
    flash('Car approved.', 'success')
    return redirect(url_for('admin_dashboard'))


@app.route('/reject_car/<car_id>', methods=['POST'])
@role_required('Admin')
def reject_car(car_id):
    cars_col.delete_one({'_id': ObjectId(car_id)})
    flash('Car rejected and removed.', 'info')
    return redirect(url_for('admin_dashboard'))


@app.route('/approve_delete/<car_id>', methods=['POST'])
@role_required('Admin')
def approve_delete(car_id):
    cars_col.delete_one({'_id': ObjectId(car_id)})
    flash('Car deletion approved.', 'success')
    return redirect(url_for('admin_dashboard'))


@app.route('/reject_delete/<car_id>', methods=['POST'])
@role_required('Admin')
def reject_delete(car_id):
    cars_col.update_one({'_id': ObjectId(car_id)}, {'$set': {'pending_delete': False}})
    flash('Car deletion rejected.', 'info')
    return redirect(url_for('admin_dashboard'))


@app.route('/send_request/<car_id>', methods=['POST'])
@role_required('Admin')
def send_request(car_id):
    """Admin sends reservation request to car owner"""
    car = cars_col.find_one({'_id': ObjectId(car_id)})
    if not car or not car.get('approved', False):
        flash('Car not found or not approved.', 'error')
        return redirect(url_for('admin_dashboard'))
    owner_id = car.get('owner_id')
    if not owner_id:
        flash('Car has no owner.', 'error')
        return redirect(url_for('admin_dashboard'))
    message = request.form.get('message', '').strip()
    requests_col.insert_one({
        'car_id': car_id,
        'owner_id': owner_id,
        'requester_id': session['user_id'],
        'guest_name': None,
        'guest_email': None,
        'guest_phone': None,
        'message': message,
        'status': 'Pending',
        'created_at': datetime.utcnow()
    })
    flash('Reservation request sent to the car owner.', 'success')
    return redirect(url_for('admin_dashboard'))


# ─── CAR CRUD (JSON API) ─────────────────────────────────────────────────────

@app.route('/cars/add', methods=['POST'])
@role_required(*CAR_MANAGE_ROLES)
def add_car():
    name     = request.form.get('name', '').strip()
    status   = request.form.get('status', 'Available')
    purpose  = request.form.get('purpose', '').strip()
    dropdate = request.form.get('dropdate', '')
    droptime_start = request.form.get('droptime_start', '')
    droptime_end   = request.form.get('droptime_end', '')

    photo_path = None
    if 'photo' in request.files:
        f = request.files['photo']
        if f and f.filename and allowed_file(f.filename):
            filename = secure_filename(f.filename)
            save_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            f.save(save_path)
            photo_path = filename

    cars_col.insert_one({
        'name': name,
        'status': status,
        'purpose': purpose,
        'dropdate': dropdate,
        'droptime_start': droptime_start,
        'droptime_end': droptime_end,
        'photo': photo_path,
        'owner_id': session['user_id'],
        'approved': status != 'Available',  # If Available, needs approval
        'pending_delete': False,
        'created_at': datetime.utcnow()
    })
    return redirect(url_for('dashboard'))


@app.route('/cars/edit/<car_id>', methods=['POST'])
@login_required
def edit_car(car_id):
    car = cars_col.find_one({'_id': ObjectId(car_id)})
    if not car or car.get('owner_id') != session['user_id']:
        flash('You do not have permission to edit this car.', 'error')
        return redirect(url_for('dashboard'))
    name     = request.form.get('name', '').strip()
    status   = request.form.get('status', 'Available')
    purpose  = request.form.get('purpose', '').strip()
    dropdate = request.form.get('dropdate', '')
    droptime_start = request.form.get('droptime_start', '')
    droptime_end   = request.form.get('droptime_end', '')

    update = {
        'name': name,
        'status': status,
        'purpose': purpose,
        'dropdate': dropdate,
        'droptime_start': droptime_start,
        'droptime_end': droptime_end,
    }

    # If changing status to Available and not already approved, set approved=False
    if status == 'Available' and not car.get('approved', False):
        update['approved'] = False
    elif status != 'Available':
        update['approved'] = True  # Other statuses don't need approval

    if 'photo' in request.files:
        f = request.files['photo']
        if f and f.filename and allowed_file(f.filename):
            filename = secure_filename(f.filename)
            f.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
            update['photo'] = filename

    cars_col.update_one({'_id': ObjectId(car_id)}, {'$set': update})
    return redirect(url_for('dashboard'))


@app.route('/cars/delete/<car_id>', methods=['POST'])
@login_required
def delete_car(car_id):
    car = cars_col.find_one({'_id': ObjectId(car_id)})
    if not car or car.get('owner_id') != session['user_id']:
        flash('You do not have permission to delete this car.', 'error')
        return redirect(url_for('dashboard'))
    # Instead of deleting, set pending_delete=True
    cars_col.update_one({'_id': ObjectId(car_id)}, {'$set': {'pending_delete': True}})
    flash('Delete request sent to admin for approval.', 'info')
    return redirect(url_for('dashboard'))


@app.route('/cars/get/<car_id>')
@login_required
def get_car(car_id):
    car = cars_col.find_one({'_id': ObjectId(car_id)})
    if not car or (car.get('owner_id') != session['user_id'] and session.get('role') not in CAR_MANAGE_ROLES):
        return jsonify({'error': 'Not found or no permission'}), 404
    car['_id'] = str(car['_id'])
    return jsonify(car)


if __name__ == '__main__':
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)
    app.run(debug=True)
