from flask_sqlalchemy import SQLAlchemy
from datetime import datetime
from flask_login import UserMixin

db = SQLAlchemy()



class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="client")
    
    is_banned = db.Column(db.Boolean, default=False)
    ban_reason = db.Column(db.String(255), nullable=True)
    banned_at = db.Column(db.DateTime, nullable=True)
    
    is_disabled = db.Column(db.Boolean, default=False)
    disabled_at = db.Column(db.DateTime, nullable=True)
    
    reviews = db.relationship('Review', back_populates='user', lazy=True)
    
    created_at = db.Column(db.DateTime, default=db.func.current_timestamp())
    updated_at = db.Column(
        db.DateTime,
        default=db.func.current_timestamp(),
        onupdate=db.func.current_timestamp()
    )

    # Flask-Login required properties
    @property
    def is_active(self):
        # Active if not banned or disabled
        if self.role == 'client':
            return not self.is_banned
        elif self.role == 'staff':
            return not self.is_disabled
        return True  # Admin always active

    
class Hotel(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    name = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text)  
    # e.g. "Free WiFi, 2 Beds, Air-Conditioned, Breakfast Included"

    address = db.Column(db.String(255))

    price_per_night = db.Column(db.Float, nullable=False)
    max_guests = db.Column(db.Integer, default=2)
    is_active = db.Column(db.Boolean, default=True)  # soft delete flag
    # Amenities / features
    has_wifi = db.Column(db.Boolean, default=False)
    has_aircon = db.Column(db.Boolean, default=False)
    has_tv = db.Column(db.Boolean, default=False)
    has_parking = db.Column(db.Boolean, default=False)
    beds = db.Column(db.Integer, default=1)
    
    rating_avg = db.Column(db.Float, default=5.0)
    image = db.Column(db.String(255))  # URL or path to image
    
    reviews = db.relationship('Review', back_populates='hotel', lazy=True)

    created_at = db.Column(db.DateTime, default=db.func.current_timestamp())
    reviews = db.relationship(
    'Review', 
    back_populates='hotel', 
    lazy=True,
    cascade="all, delete-orphan"
)
    
    
class Review(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    hotel_id = db.Column(db.Integer, db.ForeignKey('hotel.id'), nullable=False)
    rating = db.Column(db.Integer, nullable=False)
    comment = db.Column(db.Text)
    
    # Moderation / status
    is_reported = db.Column(db.Boolean, default=False)
    report_reason = db.Column(db.String(255), nullable=True)
    is_hidden = db.Column(db.Boolean, default=False)
    is_approved = db.Column(db.Boolean, default=False)  # NEW

    user = db.relationship('User', back_populates='reviews', lazy=True)
    hotel = db.relationship('Hotel', back_populates='reviews', lazy=True)
    created_at = db.Column(db.DateTime, default=db.func.current_timestamp())
    replies = db.relationship('ReviewReply', back_populates='review', cascade='all, delete-orphan')






class ReviewReply(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    review_id = db.Column(db.Integer, db.ForeignKey('review.id'), nullable=False)
    staff_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)

    reply_text = db.Column(db.Text, nullable=False)

    is_auto = db.Column(db.Boolean, default=False)  # AI / system reply
    is_edited = db.Column(db.Boolean, default=False)

    created_at = db.Column(db.DateTime, default=db.func.current_timestamp())
    updated_at = db.Column(
        db.DateTime,
        default=db.func.current_timestamp(),
        onupdate=db.func.current_timestamp()
    )
    review_id = db.Column(
        db.Integer,
        db.ForeignKey('review.id', ondelete='CASCADE'),
        nullable=False
    )

    review = db.relationship('Review', backref='replies')
    review = db.relationship(
        'Review',
        back_populates='replies'
    )
    staff = db.relationship('User', backref='review_replies')
    
class ActivityLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    action = db.Column(db.String(100))
    description = db.Column(db.String(255))

    created_at = db.Column(db.DateTime, default=db.func.current_timestamp())
    user = db.relationship('User', backref='activity_logs')
