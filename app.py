from flask import Flask, render_template, request, redirect, url_for, jsonify, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from datetime import timedelta
from functools import wraps
import os 
from flask import current_app
from flask_migrate import Migrate
from sqlalchemy import func, or_
from flask_login import login_user, logout_user, login_required, current_user, LoginManager
from datetime import datetime
from sqlalchemy import event
from sqlalchemy.engine import Engine
import sqlite3
import email
from flask_sqlalchemy import SQLAlchemy
@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

# Import db and models
from models import db, User, Hotel, Review, ReviewReply, ActivityLog

app = Flask(__name__)
app.secret_key = "your_secret_key_here"
migrate = Migrate(app, db)
# DB Config
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///database.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# Initialize database with app
db.init_app(app)

# Session Config
# app.permanent_session_lifetime = timedelta(minutes=30)
   # ✅ THIS IS REQUIRED

login_manager = LoginManager()
login_manager.login_view = "login"
login_manager.init_app(app)

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))



# Folder where uploaded hotel images will be stored
UPLOAD_FOLDER = os.path.join(os.getcwd(), 'static/uploads')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

@app.context_processor
def inject_reported_count():
    reported_count = Review.query.filter_by(is_reported=True, is_hidden=False).count()
    return dict(reported_count=reported_count)

def log_activity(user_id, action, description):
    log = ActivityLog(
        user_id=user_id,
        action=action,
        description=description
    )
    db.session.add(log)




################################################################################################################################################
#                                                               LANDING PAGE
#################################################################################################################################################
@app.route('/')
def home():
    return render_template('login.html')


#################
#   create defaults for admin < --------
####################
@app.route('/create_admin')
def create_admin():
    # Check if admin already exists
    existing_admin = User.query.filter_by(username="Admin").first()
    if existing_admin:
        return "Admin account already exists!"

    # Create admin user
    admin_user = User(
        name="System Administrator",
        email=None,
        username="Admin",
        password=generate_password_hash("admin"),  # password = admin
        role="admin"
    )

    db.session.add(admin_user)
    db.session.commit()

    return "Admin user created! Username: Admin | Password: admin"

################################################################################################################################################
#                                               STAFF
#################################################################################################################################################

# def staff_required():
#     if session.get('role') != "staff":
#         flash("Access denied. Staff only.", "danger")
#         return redirect(url_for('login'))
    

@app.route('/staff_dashboard')
@login_required
def staff_dashboard():
    # Counts (system-wide)
    pending_reviews_count = Review.query.filter_by(
        is_hidden=False,
        is_reported=False,
        is_approved=False
    ).count()

    reported_reviews_count = Review.query.filter_by(is_reported=True).count()
    hidden_reviews_count = Review.query.filter_by(is_hidden=True).count()
    hotels_count = Hotel.query.count()

    # Latest 5 pending reviews (preview)
    pending_reviews = (
        Review.query
        .filter_by(is_hidden=False, is_reported=False)
        .order_by(Review.created_at.desc())
        .limit(5)
        .all()
    )

    # 🔒 ONLY THIS STAFF'S activities
    recent_activities = (
        ActivityLog.query
        .filter(ActivityLog.user_id == current_user.id)
        .order_by(ActivityLog.created_at.desc())
        .limit(10)
        .all()
    )

    return render_template(
        'staff/staff_dashboard.html',
        pending_reviews_count=pending_reviews_count,
        reported_reviews_count=reported_reviews_count,
        hidden_reviews_count=hidden_reviews_count,
        hotels_count=hotels_count,
        pending_reviews=pending_reviews,
        recent_activities=recent_activities
    )





### MANAGE HOTELS ###
@app.route('/staff_manage_hotels')
@login_required
def staff_manage_hotels():
    # Get query param to toggle
    show_active = request.args.get('show_active', default=1, type=int)

    if show_active:
        hotels = Hotel.query.filter_by(is_active=True).all()

    return render_template('staff/staff_manage_hotels.html', hotels=hotels, show_active=bool(show_active))

## STAFF Edit HOTEL ###
@app.route('/staff/edit_hotel/<int:hotel_id>', methods=['GET', 'POST'])
@login_required
def staff_edit_hotel(hotel_id):
    admin_required()
    hotel = Hotel.query.get_or_404(hotel_id)

    if request.method == 'POST':
        hotel.name = request.form['name']
        hotel.address = request.form.get('address', '')
        hotel.price_per_night = float(request.form['price_per_night'])
        hotel.max_guests = int(request.form.get('max_guests', 2))
        hotel.beds = int(request.form.get('beds', 1))
        hotel.description = request.form.get('description', '')

        # Amenities
        hotel.has_wifi = 'has_wifi' in request.form
        hotel.has_aircon = 'has_aircon' in request.form
        hotel.has_tv = 'has_tv' in request.form
        hotel.has_parking = 'has_parking' in request.form

        # Update image if uploaded
        image_file = request.files.get('image')
        if image_file and image_file.filename:
            from werkzeug.utils import secure_filename
            filename = secure_filename(image_file.filename)
            image_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            image_file.save(image_path)
            hotel.image_filename = filename  # Assuming you added `image_filename` column
            
        log_activity(current_user.id, 'hotel_updated', f'Updated hotel "{hotel.name}" (ID {hotel.id})')

        db.session.commit()
        flash('Hotel updated successfully!', 'success')
        return redirect(url_for('staff_manage_hotels'))

    # GET request – show edit form
    return render_template('staff/staff_edit_hotel.html', hotel=hotel)


### VIEW USERS ###
@app.route('/staff_view_users', endpoint='staff_view_users')
@login_required
def view_clients():
    # Active clients first (is_banned=False), then banned clients, sorted by created_at
    client_list = User.query.filter_by(role='client') \
        .order_by(User.is_banned.asc(), User.created_at.desc()).all()
    return render_template('staff/view_users.html', client_list=client_list)



### BAN USER ###
@app.route('/ban_user/<int:user_id>', methods=['POST'])
@login_required
def ban_user(user_id):
    
    user = User.query.get_or_404(user_id)

    # Toggle ban
    user.is_banned = True
    user.ban_reason = request.form.get('ban_reason', 'Violation of rules')
    user.banned_at = db.func.current_timestamp()
    db.session.commit()

    flash(f"{user.name} has been banned.", "success")
    return redirect(url_for('staff_view_users'))

##  MANAGE REVIEWS ###
@app.route('/staff_manage_reviews')
@login_required
def staff_manage_reviews():
    # Fetch all reviews
    reviews = Review.query.order_by(Review.created_at.desc()).all()
    
    return render_template(
        'staff/staff_manage_reviews.html',
        reviews=reviews
    )


## # List reported reviews
@app.route('/staff_reported_reviews')
@login_required
def staff_reported_reviews():
    # Fetch reported reviews
    reported_reviews = Review.query.filter_by(is_reported=True, is_hidden=False).all()
    return render_template('staff/staff_reported_reviews.html', reported_reviews=reported_reviews)


## Action route to approve or hide reported review
@app.route('/staff/reported_reviews_action/<int:review_id>', methods=['POST'])
@login_required
def staff_reported_reviews_action(review_id):
    action = request.form.get('action')
    review = Review.query.get_or_404(review_id)

    if action == 'approve':
        review.is_reported = False
        db.session.commit()
        flash('Review approved successfully.', 'success')
    elif action == 'hide':
        review.is_hidden = True
        db.session.commit()
        flash('Review hidden successfully.', 'warning')
    return redirect(url_for('staff_reported_reviews'))


# List pending reviews
@app.route('/staff/pending_reviews')
@login_required
def staff_pending_reviews():
    pending_reviews = Review.query.filter_by(is_approved=False, is_hidden=False).order_by(Review.created_at.desc()).all()
    return render_template('staff/staff_pending_reviews.html', pending_reviews=pending_reviews)
    
# View a specific review
@app.route('/staff/review/<int:review_id>')
@login_required
def staff_view_review(review_id):
    review = Review.query.get_or_404(review_id)
    return render_template('staff/staff_view_review.html', review=review)

# List hidden reviews
@app.route('/staff/hidden_reviews')
@login_required
def staff_hidden_reviews():
    # Only fetch reviews hidden by this staff? Or all hidden?
    hidden_reviews = Review.query.filter_by(is_hidden=True).order_by(Review.created_at.desc()).all()
    
    return render_template(
        'staff/staff_hidden_reviews.html',
        hidden_reviews=hidden_reviews
    )



# Hide a review
@app.route('/staff/hide_review/<int:review_id>', methods=['POST'])
@login_required
def staff_hide_review(review_id):
    review = Review.query.get_or_404(review_id)
    review.is_hidden = True
    # Log this action
    log_activity(
        user_id=current_user.id,
        action='Hide Review',
        description=f'Hidden review ID {review.id} for hotel "{review.hotel.name}".'
    )
    db.session.commit()
    flash('Review hidden successfully.', 'danger')
    
    # Redirect back to the page where the request came from
    return redirect(request.referrer or url_for('staff_manage_reviews'))

# Unhide a review
@app.route('/staff/unhide_review/<int:review_id>', methods=['POST'])
@login_required
def staff_unhide_review(review_id):
    review = Review.query.get_or_404(review_id)
    review.is_hidden = False
    review.is_approved = True  # Mark as approved when unhidden
    log_activity(
        user_id=current_user.id,
        action='Unhide Review',
        description=f'Unhidden review ID {review.id} for hotel "{review.hotel.name}".'
    )
    db.session.commit()
    flash('Review has been unhidden.', 'success')
    return redirect(url_for('staff_hidden_reviews'))

# Reply to a review
@app.route('/staff/reply_review/<int:review_id>', methods=['GET', 'POST'])
@login_required
def staff_reply_review(review_id):
    review = Review.query.get_or_404(review_id)

    if request.method == 'POST':
        reply_text = request.form.get('reply_text')
        if reply_text:
            reply = ReviewReply(
                review_id=review.id,
                staff_id=current_user.id,
                reply_text=reply_text,
                is_auto=False
            )
            db.session.add(reply)
            db.session.commit()
            flash("Reply submitted successfully!", "success")
            return redirect(url_for('staff_view_review', review_id=review.id))
        else:
            flash("Reply cannot be empty.", "danger")
    
    log = ActivityLog(
    user_id=current_user.id,
    action="Reply Review",
    description=f"Replied to review #{review.id}"
)
    db.session.add(log)
    db.session.commit()


    return render_template('staff/staff_reply_review.html', review=review)

# Approve a review
@app.route('/staff/approve_review/<int:review_id>', methods=['POST'])
@login_required
def staff_approve_review(review_id):
    review = Review.query.get_or_404(review_id)
    review.is_approved = True
    # Log this action
    log_activity(
        user_id=current_user.id,
        action='Approve Review',
        description=f'Approved review ID {review.id} for hotel "{review.hotel.name}".'
    )
    db.session.commit()
    flash('Review approved successfully.', 'success')
    return redirect(url_for('staff_pending_reviews'))






################################################################################################################################################
#                                               ADMIN
#################################################################################################################################################

    
#### ADMIN DASHBOARD ###
from sqlalchemy import func, or_
def admin_required():
    if current_user.role != "admin":
        flash("Access denied. Admins only.", "danger")
        return redirect(request.referrer or url_for('login'))
    
@app.route('/admin_dashboard')
@login_required
def admin_dashboard():
    admin_required()

    # Active staff
    staff_count = User.query.filter_by(
        role='staff',
        is_disabled=False
    ).count()

    # Active hotels
    total_hotels = Hotel.query.filter_by(is_active=True).count()

    # Total reviews
    total_reviews = Review.query.count()

    # Reported reviews
    reported_reviews = Review.query.filter_by(
        is_reported=True,
        is_hidden=False
    ).count()

    # ✅ Average rating safely inside route
    avg_rating = db.session.query(
        func.round(func.avg(Review.rating), 1)
    ).filter(
        or_(Review.is_hidden == False, Review.is_hidden == None)
    ).scalar() or 0

    return render_template(
        'admin/admin_dashboard.html',
        staff_count=staff_count,
        total_hotels=total_hotels,
        total_reviews=total_reviews,
        reported_reviews=reported_reviews,
        avg_rating=avg_rating
    )



### VIEW CLIENTS ###
@app.route('/admin/view_clients', endpoint='admin_view_clients')
@login_required
def view_clients():
    admin_required()
    # Active clients first (is_banned=False), then banned clients, sorted by created_at
    client_list = User.query.filter_by(role='client') \
        .order_by(User.is_banned.asc(), User.created_at.desc()).all()
    return render_template('admin/view_clients.html', client_list=client_list)


## BAN CLIENT ###
@app.route('/admin/ban_client/<int:user_id>', methods=['POST'], endpoint='admin_ban_client')
@login_required
def ban_client(user_id):
    admin_required()
    user = User.query.get_or_404(user_id)
    user.is_banned = True
    user.ban_reason = request.form.get('ban_reason', 'No reason provided')
    user.banned_at = db.func.current_timestamp()
    db.session.commit()
    flash(f'{user.name} has been banned.', 'success')
    return redirect(url_for('admin_view_clients'))

## permanent DELETE CLIENT ###
@app.route('/admin/delete_client/<int:user_id>', methods=['POST'], endpoint='admin_delete_client')
@login_required
def delete_client(user_id):
    admin_required()
    user = User.query.get_or_404(user_id)
    db.session.delete(user)
    db.session.commit()
    flash(f'{user.name} has been permanently deleted.', 'success')
    return redirect(url_for('admin_view_clients'))


### VIEW STAFF ###
@app.route('/view_staff', methods=['GET', 'POST'])
@login_required
def view_staff():
    admin_required()
    

    # Handle deletion
    if request.method == 'POST':
        staff_id = request.form.get('delete_id')
        if staff_id:
            staff = User.query.filter_by(id=int(staff_id), role='staff').first()
            if staff:
                db.session.delete(staff)
                db.session.commit()
                flash(f"Staff {staff.name} deleted successfully.", "success")
            else:
                flash("Staff not found.", "danger")
        return redirect(url_for('view_staff'))

    # Render staff list
    staff_list = User.query.filter_by(role='staff').all()
    return render_template('admin/view_staff.html', staff_list=staff_list)

### ADD STAFF ###
@app.route('/add_staff', methods=['GET', 'POST'])
@login_required
def add_staff():
    res = admin_required()
    if res:  # if admin_required returns a redirect
        return res

    if request.method == 'POST':
        name = request.form.get('name')
        username = request.form.get('username')
        email = request.form.get('email')
        role = request.form.get('role', 'staff')
        password = request.form.get('password')

        if not (name and username and password):
            flash("Name, username, and password are required.", "danger")
            return redirect(url_for('add_staff'))

        # Hash password
        hashed_password = generate_password_hash(password)

        # Create staff user
        new_staff = User(
            name=name,
            username=username,
            email=email,
            role=role,
            password=hashed_password
        )
        db.session.add(new_staff)
        db.session.commit()

        flash(f"Staff {name} added successfully.", "success")
        return redirect(url_for('view_staff'))

    return render_template('admin/add_staff.html')

### MANAGE HOTELS ###
@app.route('/admin/manage_hotels')
@login_required
def manage_hotels():
    admin_required()
    # Get query param to toggle
    show_inactive = request.args.get('show_inactive', default=0, type=int)

    if show_inactive:
        hotels = Hotel.query.filter_by(is_active=False).all()
    else:
        hotels = Hotel.query.filter_by(is_active=True).all()

    return render_template('admin/manage_hotels.html', hotels=hotels, show_inactive=bool(show_inactive))



### ADD HOTEL ###
@app.route('/admin/add_hotel', methods=['GET', 'POST'])
@login_required
def add_hotel():
    admin_required()  # ensure only admins can access

    if request.method == 'POST':
        # Get form data
        name = request.form['name']
        address = request.form.get('address', '')
        price_per_night = request.form['price_per_night']
        max_guests = request.form.get('max_guests', 2)
        beds = request.form.get('beds', 1)
        description = request.form.get('description', '')

        # Amenities
        has_wifi = 'has_wifi' in request.form
        has_aircon = 'has_aircon' in request.form
        has_tv = 'has_tv' in request.form
        has_parking = 'has_parking' in request.form

        # Handle image upload
        image_file = request.files.get('image')
        image_filename = None
        if image_file and image_file.filename:
            from werkzeug.utils import secure_filename
            image_filename = secure_filename(image_file.filename)
            save_path = os.path.join(app.config['UPLOAD_FOLDER'], image_filename)
            image_file.save(save_path)

        # Create hotel record
        hotel = Hotel(
            name=name,
            address=address,
            price_per_night=price_per_night,
            max_guests=max_guests,
            beds=beds,
            description=description,
            has_wifi=has_wifi,
            has_aircon=has_aircon,
            has_tv=has_tv,
            has_parking=has_parking,
            image=image_filename,
        )
        log_activity(
        current_user.get_id(),
        'hotel_created',
        f'Added hotel "{hotel.name}" (ID {hotel.id})'
    )

        db.session.add(hotel)
        db.session.commit()

        flash('Hotel added successfully!', 'success')
        return redirect(url_for('manage_hotels'))

    # GET request – show form
    return render_template('admin/add_hotel.html')

### EDIT HOTEL ###
@app.route('/admin/edit_hotel/<int:hotel_id>', methods=['GET', 'POST'])
@login_required
def edit_hotel(hotel_id):
    admin_required()
    hotel = Hotel.query.get_or_404(hotel_id)

    if request.method == 'POST':
        hotel.name = request.form['name']
        hotel.address = request.form.get('address', '')
        hotel.price_per_night = float(request.form['price_per_night'])
        hotel.max_guests = int(request.form.get('max_guests', 2))
        hotel.beds = int(request.form.get('beds', 1))
        hotel.description = request.form.get('description', '')

        # Amenities
        hotel.has_wifi = 'has_wifi' in request.form
        hotel.has_aircon = 'has_aircon' in request.form
        hotel.has_tv = 'has_tv' in request.form
        hotel.has_parking = 'has_parking' in request.form

        # Update image if uploaded
        image_file = request.files.get('image')
        if image_file and image_file.filename:
            from werkzeug.utils import secure_filename
            filename = secure_filename(image_file.filename)
            image_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            image_file.save(image_path)
            hotel.image_filename = filename  # Assuming you added `image_filename` column
            
        log_activity(current_user.id, 'hotel_updated', f'Updated hotel "{hotel.name}" (ID {hotel.id})')

        db.session.commit()
        flash('Hotel updated successfully!', 'success')
        return redirect(url_for('manage_hotels'))

    # GET request – show edit form
    return render_template('admin/edit_hotel.html', hotel=hotel)

###  DELETE HOTEL  ###
@app.route('/admin/delete_hotel/<int:hotel_id>', methods=['POST'])
@login_required
def delete_hotel(hotel_id):
    admin_required()

    hotel = Hotel.query.get_or_404(hotel_id)
    hotel.is_active = False

    log_activity(
        current_user.get_id(),
        'hotel_soft_deleted',
        f'Soft deleted hotel "{hotel.name}" (ID {hotel.id})'
    )

    db.session.commit()
    flash("Hotel has been marked as inactive.", "success")
    return redirect(url_for('manage_hotels'))

### PERMANENT DELETE HOTEL ###
@app.route('/admin/permanent_delete_hotel/<int:hotel_id>', methods=['POST'])
@login_required
def permanent_delete_hotel(hotel_id):
    admin_required()
    
    hotel = Hotel.query.get_or_404(hotel_id)

    # Delete associated reviews properly
    for review in hotel.reviews:
        # Delete replies to this review first if any
        for reply in review.replies:
            db.session.delete(reply)
        db.session.delete(review)

    # Optionally delete bookings if you have a Booking table
    # for booking in hotel.bookings:
    #     db.session.delete(booking)

    # Delete hotel image if exists
    if hotel.image:
        image_path = os.path.join(current_app.config.get('UPLOAD_FOLDER', ''), hotel.image)
        if os.path.exists(image_path):
            os.remove(image_path)
            
    log_activity(
current_user.get_id(),
'hotel_permanent_deleted',
f'Permanent deleted hotel "{hotel.name}" (ID {hotel.id})'
)

    # Finally, delete the hotel
    db.session.delete(hotel)
    db.session.commit()

    flash("Hotel and all associated reviews have been permanently deleted.", "success")
    return redirect(url_for('manage_hotels'))

## View REPORTED REVIEWS ###
@app.route('/reported_reviews')
@login_required
def reported_reviews():
    admin_required()  # Make sure only admin can access

    # Fetch all reviews that have been reported
    reported = Review.query.filter_by(is_reported=True).order_by(Review.created_at.desc()).all()

    return render_template('admin/reported_reviews.html', reported_reviews=reported)

# Action route to approve or hide
## APPROVE OR HIDE REPORTED REVIEW ###
@app.route('/admin/reported_reviews/action/<int:review_id>', methods=['POST'])
@login_required
def reported_reviews_action(review_id):
    admin_required()
    action = request.form.get('action')  # 'approve' or 'hide'
    review = Review.query.get_or_404(review_id)

    if action == 'approve':
        review.is_reported = False
        review.report_reason = None
        review.is_hidden = False  # make sure it’s visible
        flash('Review approved and unflagged.', 'success')
    elif action == 'hide':
        review.is_hidden = True  # hide from public
        flash('Review hidden from public.', 'warning')
    else:
        flash('Invalid action.', 'danger')

    db.session.commit()
    return redirect(url_for('reported_reviews'))

## DELETE REVIEW ###
@app.route('/admin/reviews/delete/<int:review_id>', methods=['POST'])
@login_required
def delete_review(review_id):
    admin_required()

    review = Review.query.get_or_404(review_id)

    db.session.delete(review)
    db.session.commit()

    flash('Review permanently deleted.', 'danger')
    return redirect(url_for('reported_reviews'))

### DISABLE USER ###
@app.route('/disable_user/<int:user_id>')
@login_required
def disable_user(user_id):
    admin_required()
    user = User.query.get_or_404(user_id)
    user.is_disabled = True
    user.disabled_at = datetime.utcnow()
    db.session.commit()
    flash("User has been disabled.", "warning")
    return redirect(request.referrer)

### VIEW ACTIVITY LOGS ###
@app.route('/admin/activities')
@login_required
def admin_activities():
    admin_required()

    activities = (
        ActivityLog.query
        
        .order_by(ActivityLog.created_at.desc())
        .limit(50)
        .all()
    )
    
    return render_template(
        'admin/activities.html',
        activities=activities
    )

################################################################################################################################################
#                                               Customer
#################################################################################################################################################

@app.route('/customer_home')
@login_required
def customer_home():
    hotels = Hotel.query.filter_by(is_active=True)

    # Get filter parameters
    sort_by = request.args.get('sort', 'rating')
    max_price = request.args.get('max_price', type=float)
    min_rating = request.args.get('min_rating', type=float)
    amenities = request.args.getlist('amenities')  # e.g., ['wifi', 'aircon']

    # Apply price filter
    if max_price is not None:
        hotels = hotels.filter(Hotel.price_per_night <= max_price)

    # Apply rating filter
    if min_rating is not None:
        hotels = hotels.filter(Hotel.rating_avg >= min_rating)

    # Apply amenities filter
    if 'wifi' in amenities:
        hotels = hotels.filter(Hotel.has_wifi == True)
    if 'aircon' in amenities:
        hotels = hotels.filter(Hotel.has_aircon == True)
    if 'tv' in amenities:
        hotels = hotels.filter(Hotel.has_tv == True)
    if 'parking' in amenities:
        hotels = hotels.filter(Hotel.has_parking == True)

    # Apply sorting
    if sort_by == 'price':
        hotels = hotels.order_by(Hotel.price_per_night.asc())
    else:  # rating
        hotels = hotels.order_by(Hotel.rating_avg.desc())

    hotels = hotels.all()

    return render_template(
        'customer/customer_home.html',
        hotels=hotels,
        sort_by=sort_by,
        max_price=max_price,
        min_rating=min_rating,
        amenities=amenities
    )
    
def generate_auto_reply(review):
    reply_templates = {
        5: "Thank you for your outstanding review! We're thrilled that you had an excellent experience and hope to welcome you back soon.",
        4: "We appreciate your positive feedback! It's wonderful to know you enjoyed your stay, and we look forward to serving you again.",
        3: "Thank you for your review. We value your feedback and will continue improving to make your next visit even better.",
        2: "We're sorry your experience was below expectations. Your feedback helps us address issues and improve our services.",
        1: "We sincerely apologize for your unsatisfactory experience. Please reach out to us so we can resolve your concerns promptly."
    }
    return reply_templates.get(review.rating, "Thank you for your feedback!")


    
@app.route('/write_review/<int:hotel_id>', methods=['GET', 'POST'])
@login_required
def write_review(hotel_id):
    hotel = Hotel.query.get_or_404(hotel_id)

    if request.method == 'POST':
        rating = int(request.form['rating'])
        comment = request.form['comment']

        # Create review
        review = Review(
            user_id=current_user.id,
            hotel_id=hotel.id,
            rating=rating,
            comment=comment
        )
        db.session.add(review)
        db.session.commit()

        # Generate professional automated reply
        auto_reply_text = generate_auto_reply(review)
        auto_reply = ReviewReply(
            review_id=review.id,
            staff_id=1,  # System user
            reply_text=auto_reply_text,
            is_auto=True
        )
        db.session.add(auto_reply)
        db.session.commit()

        flash("Review submitted!", "success")
        return redirect(url_for('hotel_details', hotel_id=hotel.id))

    return render_template('customer/write_review.html', hotel=hotel)






@app.route('/hotel_details/<int:hotel_id>')
@login_required
def hotel_details(hotel_id):
    hotel = Hotel.query.get_or_404(hotel_id)
    reviews = Review.query.filter_by(hotel_id=hotel.id, is_hidden=False).order_by(Review.created_at.desc()).all()
    current_user_id = session.get('user_id')
    
    return render_template('customer/hotel_details.html', hotel=hotel, reviews=reviews, current_user_id=current_user_id)


@app.route('/report_review/<int:review_id>', methods=['POST'])
@login_required
def report_review(review_id):
    review = Review.query.get_or_404(review_id)
    current_user_id = session.get('user_id')

    if review.user_id == current_user_id:
        flash("You cannot report your own review.", "danger")
        return redirect(request.referrer)

    report_reason = request.form.get('report_reason')
    review.is_reported = True
    review.report_reason = report_reason

    db.session.commit()
    flash("Review has been reported. Thank you!", "success")
    return redirect(request.referrer)





################################################################################################################################################
#                                               Registration
#################################################################################################################################################
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        data = request.form

        name = data.get('name')
        email = data.get('email')
        username = data.get('username')
        password = data.get('password')
        confirm = data.get('confirm')

        # Required fields
        if not all([name, email, username, password, confirm]):
            flash("All fields are required!", "danger")
            return redirect(url_for('register'))

        # Password match
        if password != confirm:
            flash("Passwords do not match!", "danger")
            return redirect(url_for('register'))

        # Client-only registration
        role = "client"

        # Check duplicates
        existing = User.query.filter(
            (User.username == username) | (User.email == email)
        ).first()

        if existing:
            flash("Username or Email already exists!", "danger")
            return redirect(url_for('register'))

        # Create user
        hashed = generate_password_hash(password)

        user = User(
            name=name,
            email=email,
            username=username,
            password=hashed,
            role=role
        )

        db.session.add(user)
        db.session.commit()

        flash("Registration successful! You can now log in.", "success")
        return redirect(url_for('login'))

    return render_template('register.html')


@app.route('/dashboard')
def dashboard():
    if "user" not in session:
        return redirect(url_for('login'))
    return f"Welcome, {session['user']}!"
################################################################################################################################################
#                                               Login
#################################################################################################################################################

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username_or_email = request.form.get('username')
        password = request.form.get('password')

        # Query user by username or email
        user = User.query.filter(
            (User.username == username_or_email) |
            (User.email == username_or_email)
        ).first()

        if not user:
            flash("Invalid username or email.", "danger")
            return redirect(url_for('login'))

        if not check_password_hash(user.password, password):
            flash("Incorrect password.", "danger")
            return redirect(url_for('login'))

        # 🚫 Check banned/disabled
        if user.role == 'client' and user.is_banned:
            flash("Your account has been banned.", "danger")
            return redirect(url_for('login'))

        if user.role == 'staff' and user.is_disabled:
            flash("Your staff account is disabled.", "danger")
            return redirect(url_for('login'))

        # ✅ Log in user
        login_user(user, remember=True)  # Flask-Login

        # Redirect based on role
        if user.role == 'admin':
            return redirect(url_for('admin_dashboard'))
        elif user.role == 'staff':
            return redirect(url_for('staff_dashboard'))
        else:
            return redirect(url_for('customer_home'))

    # GET request
    return render_template('login.html')



################################################################################################################################################
#                                               LOGOUT
#################################################################################################################################################
# @app.route('/logout')
# def logout():
#     session.clear()
#     flash("You have been logged out.", "info")
#     return redirect(url_for('login'))

@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "success")
    return redirect(url_for('login'))

# --- Main ---
if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(debug=True)