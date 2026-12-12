import os, secrets
from datetime import datetime, timedelta, timezone
from functools import wraps
import requests
from flask import Flask, render_template, request, redirect, url_for, flash, abort
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-only-change-this-secret')
db_url = os.environ.get('DATABASE_URL', 'sqlite:///marck_predictions.db')
if db_url.startswith('postgres://'): db_url = db_url.replace('postgres://', 'postgresql://', 1)
app.config['SQLALCHEMY_DATABASE_URI'] = db_url
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {'pool_pre_ping': True}
db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message_category = 'info'
PRICE, CURRENCY, DAYS = 100000, 'UGX', 30
FLW = 'https://api.flutterwave.com/v3'
def now(): return datetime.now(timezone.utc)
def utc(v): return v.replace(tzinfo=timezone.utc) if v and v.tzinfo is None else v

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), default='member', nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=True)
    full_name = db.Column(db.String(160), nullable=True)
    def set_password(self, p): self.password_hash = generate_password_hash(p)
    def check_password(self, p): return check_password_hash(self.password_hash, p)
    @property
    def active_subscription(self):
        return Subscription.query.filter(Subscription.user_id == self.id, Subscription.ends_at > now()).order_by(Subscription.ends_at.desc()).first()

class Prediction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    competition = db.Column(db.String(120), nullable=False)
    home_team = db.Column(db.String(120), nullable=False)
    away_team = db.Column(db.String(120), nullable=False)
    kickoff = db.Column(db.DateTime, nullable=True)
    pick = db.Column(db.String(80), nullable=False)
    confidence = db.Column(db.Integer, nullable=False, default=50)
    over25 = db.Column(db.String(30), default='Not provided')
    btts = db.Column(db.String(30), default='Not provided')
    correct_score = db.Column(db.String(30), default='Not provided')
    access = db.Column(db.String(10), default='free', nullable=False)
    status = db.Column(db.String(20), default='upcoming', nullable=False)
    notes = db.Column(db.Text, default='')
    published = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=now)

class Payment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    tx_ref = db.Column(db.String(100), unique=True, nullable=False, index=True)
    amount = db.Column(db.Integer, nullable=False, default=PRICE)
    currency = db.Column(db.String(8), nullable=False, default=CURRENCY)
    network = db.Column(db.String(20), nullable=False)
    phone_number = db.Column(db.String(30), nullable=False)
    status = db.Column(db.String(20), nullable=False, default='pending')
    flutterwave_id = db.Column(db.String(80))
    provider_reference = db.Column(db.String(120))
    created_at = db.Column(db.DateTime, default=now, nullable=False)
    user = db.relationship('User', backref=db.backref('payments', lazy=True))

class Subscription(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    payment_id = db.Column(db.Integer, db.ForeignKey('payment.id'), nullable=False, unique=True)
    starts_at = db.Column(db.DateTime, nullable=False)
    ends_at = db.Column(db.DateTime, nullable=False)
    user = db.relationship('User', backref=db.backref('subscriptions', lazy=True))

@login_manager.user_loader
def load_user(uid): return db.session.get(User, int(uid))
def admin_required(fn):
    @wraps(fn)
    @login_required
    def wrapped(*a, **kw):
        if current_user.role != 'admin': abort(403)
        return fn(*a, **kw)
    return wrapped
def has_vip(user): return user.is_authenticated and (user.role == 'admin' or user.active_subscription is not None)
def flw_headers():
    key = os.environ.get('FLW_SECRET_KEY', '').strip()
    if not key: raise RuntimeError('FLW_SECRET_KEY is not configured')
    return {'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json', 'Accept': 'application/json'}
def verify_payment(txid, payment):
    r = requests.get(f'{FLW}/transactions/{txid}/verify', headers=flw_headers(), timeout=25); r.raise_for_status()
    body = r.json(); data = body.get('data') or {}
    if body.get('status') != 'success' or str(data.get('tx_ref')) != payment.tx_ref: raise ValueError('Transaction reference mismatch')
    if str(data.get('status', '')).lower() != 'successful': raise ValueError('Payment is not successful')
    if str(data.get('currency', '')).upper() != CURRENCY or float(data.get('amount') or 0) < PRICE: raise ValueError('Payment amount or currency mismatch')
    return data
def activate(payment, data):
    if payment.status == 'successful': return
    payment.status = 'successful'; payment.flutterwave_id = str(data.get('id') or ''); payment.provider_reference = str(data.get('flw_ref') or '')
    current = Subscription.query.filter(Subscription.user_id == payment.user_id, Subscription.ends_at > now()).order_by(Subscription.ends_at.desc()).first()
    start = utc(current.ends_at) if current else now()
    db.session.add(Subscription(user_id=payment.user_id, payment_id=payment.id, starts_at=start, ends_at=start + timedelta(days=DAYS)))
    db.session.commit()

@app.context_processor
def context(): return {'year': datetime.now().year, 'vip_price': PRICE, 'vip_days': DAYS}
@app.route('/')
def home():
    allp = Prediction.query.filter_by(published=True).order_by(Prediction.kickoff.asc(), Prediction.created_at.desc()).all()
    return render_template('home.html', predictions=[p for p in allp if p.access == 'free'], vip_count=sum(p.access == 'vip' for p in allp))
@app.route('/vip')
def vip():
    if not current_user.is_authenticated:
        flash('Create an account or sign in to subscribe to VIP.', 'info'); return redirect(url_for('register'))
    active = has_vip(current_user)
    picks = Prediction.query.filter_by(published=True, access='vip').order_by(Prediction.kickoff.asc(), Prediction.created_at.desc()).all() if active else []
    return render_template('vip.html', predictions=picks, has_vip=active)
@app.route('/results')
def results():
    done = Prediction.query.filter(Prediction.published.is_(True), Prediction.status.in_(['won','lost','void'])).order_by(Prediction.created_at.desc()).all()
    return render_template('results.html', predictions=done)
@app.route('/register', methods=['GET','POST'])
def register():
    if current_user.is_authenticated: return redirect(url_for('home'))
    if request.method == 'POST':
        username=request.form.get('username','').strip(); email=request.form.get('email','').strip().lower(); name=request.form.get('full_name','').strip(); password=request.form.get('password','')
        if not all([username,email,name]) or len(password)<8:
            flash('Complete all fields. Password must be at least 8 characters.','error'); return render_template('register.html')
        if User.query.filter((db.func.lower(User.username)==username.lower()) | (db.func.lower(User.email)==email)).first():
            flash('That username or email is already registered.','error'); return render_template('register.html')
        u=User(username=username,email=email,full_name=name,role='member'); u.set_password(password); db.session.add(u); db.session.commit(); login_user(u)
        flash('Account created. You can now subscribe to VIP.','success'); return redirect(url_for('vip'))
    return render_template('register.html')
@app.route('/login', methods=['GET','POST'])
def login():
    if current_user.is_authenticated: return redirect(url_for('admin') if current_user.role=='admin' else url_for('vip'))
    if request.method=='POST':
        u=User.query.filter_by(username=request.form.get('username','').strip()).first()
        if u and u.check_password(request.form.get('password','')):
            login_user(u); return redirect(url_for('admin') if u.role=='admin' else url_for('vip'))
        flash('Incorrect username or password.','error')
    return render_template('login.html')
@app.route('/logout')
@login_required
def logout(): logout_user(); return redirect(url_for('home'))
@app.route('/subscribe', methods=['GET','POST'])
@login_required
def subscribe():
    if has_vip(current_user): flash('Your VIP subscription is already active.','success'); return redirect(url_for('vip'))
    if request.method=='POST':
        phone=request.form.get('phone_number','').strip(); network=request.form.get('network','').strip().upper(); digits=''.join(c for c in phone if c.isdigit())
        if network not in ('MTN','AIRTEL') or len(digits) not in (10,12) or not digits.startswith(('07','03','2567','2563')):
            flash('Choose MTN or Airtel and enter a valid Uganda mobile number.','error'); return render_template('subscribe.html')
        if not current_user.email: flash('An email address is required for payment.','error'); return redirect(url_for('register'))
        ref='MARCK-'+secrets.token_urlsafe(18); payment=Payment(user_id=current_user.id,tx_ref=ref,network=network,phone_number=phone); db.session.add(payment); db.session.commit()
        base=os.environ.get('BASE_URL',request.url_root.rstrip('/')).rstrip('/')
        payload={'amount':PRICE,'currency':CURRENCY,'email':current_user.email,'tx_ref':ref,'phone_number':phone,'fullname':current_user.full_name or current_user.username,'network':network,'redirect_url':base+url_for('payment_return')}
        try:
            r=requests.post(f'{FLW}/charges?type=mobile_money_uganda',headers=flw_headers(),json=payload,timeout=30); data=r.json()
            if r.ok and data.get('status')=='success':
                link=((data.get('meta') or {}).get('authorization') or {}).get('redirect')
                if link: return redirect(link)
                flash('Payment request sent. Approve the prompt on your phone, then wait for confirmation.','info'); return redirect(url_for('payment_status',tx_ref=ref))
            payment.status='failed'; db.session.commit(); flash('Flutterwave could not start payment: '+str(data.get('message','Unknown error')),'error')
        except (requests.RequestException,ValueError,RuntimeError):
            payment.status='failed'; db.session.commit(); app.logger.exception('Flutterwave initiation failed'); flash('Could not start payment. Check your Flutterwave settings.','error')
    return render_template('subscribe.html')
@app.route('/payment/return')
@login_required
def payment_return():
    ref=request.args.get('tx_ref','').strip(); txid=request.args.get('transaction_id','').strip(); p=Payment.query.filter_by(tx_ref=ref,user_id=current_user.id).first()
    if not p: flash('Payment reference not found.','error'); return redirect(url_for('vip'))
    if txid:
        try: activate(p,verify_payment(txid,p)); flash('Payment confirmed. Your VIP membership is active.','success'); return redirect(url_for('vip'))
        except (requests.RequestException,ValueError,RuntimeError): app.logger.exception('Return verification failed')
    flash('Payment is still being confirmed. Check again shortly.','info'); return redirect(url_for('payment_status',tx_ref=ref))
@app.route('/payment/status/<tx_ref>')
@login_required
def payment_status(tx_ref):
    p=Payment.query.filter_by(tx_ref=tx_ref,user_id=current_user.id).first_or_404(); return render_template('payment_status.html',payment=p)
@app.post('/webhooks/flutterwave')
def flutterwave_webhook():
    secret=os.environ.get('FLW_WEBHOOK_SECRET',''); received=request.headers.get('verif-hash','')
    if not secret or not received or not secrets.compare_digest(secret,received): abort(401)
    data=(request.get_json(silent=True) or {}).get('data') or {}; ref=str(data.get('tx_ref') or ''); txid=str(data.get('id') or '')
    p=Payment.query.filter_by(tx_ref=ref).first()
    if not p or not txid: return '',200
    try: activate(p,verify_payment(txid,p))
    except (requests.RequestException,ValueError,RuntimeError): app.logger.exception('Webhook verification failed'); return '',500
    return '',200
@app.route('/admin')
@admin_required
def admin(): return render_template('admin.html',predictions=Prediction.query.order_by(Prediction.created_at.desc()).all())
@app.route('/admin/predictions/new',methods=['GET','POST'])
@admin_required
def new_prediction():
    if request.method=='POST':
        try:
            confidence=int(request.form.get('confidence','50'))
            if not 1<=confidence<=99: raise ValueError()
        except ValueError: flash('Confidence must be a whole number from 1 to 99.','error'); return render_template('prediction_form.html',prediction=None)
        raw=request.form.get('kickoff','').strip(); p=Prediction(competition=request.form.get('competition','').strip(),home_team=request.form.get('home_team','').strip(),away_team=request.form.get('away_team','').strip(),kickoff=datetime.fromisoformat(raw) if raw else None,pick=request.form.get('pick','').strip(),confidence=confidence,over25=request.form.get('over25','Not provided'),btts=request.form.get('btts','Not provided'),correct_score=request.form.get('correct_score','').strip() or 'Not provided',access=request.form.get('access','free'),notes=request.form.get('notes','').strip(),published=request.form.get('published')=='on')
        if not all([p.competition,p.home_team,p.away_team,p.pick]): flash('Competition, both teams and main prediction are required.','error'); return render_template('prediction_form.html',prediction=None)
        if p.access not in ('free','vip'): p.access='free'
        db.session.add(p); db.session.commit(); flash('Prediction saved.','success'); return redirect(url_for('admin'))
    return render_template('prediction_form.html',prediction=None)
@app.route('/admin/predictions/<int:prediction_id>/edit',methods=['GET','POST'])
@admin_required
def edit_prediction(prediction_id):
    p=db.get_or_404(Prediction,prediction_id)
    if request.method=='POST':
        try:
            confidence=int(request.form.get('confidence','50'))
            if not 1<=confidence<=99: raise ValueError()
        except ValueError: flash('Confidence must be a whole number from 1 to 99.','error'); return render_template('prediction_form.html',prediction=p)
        p.competition=request.form.get('competition','').strip(); p.home_team=request.form.get('home_team','').strip(); p.away_team=request.form.get('away_team','').strip(); raw=request.form.get('kickoff','').strip(); p.kickoff=datetime.fromisoformat(raw) if raw else None; p.pick=request.form.get('pick','').strip(); p.confidence=confidence; p.over25=request.form.get('over25','Not provided'); p.btts=request.form.get('btts','Not provided'); p.correct_score=request.form.get('correct_score','').strip() or 'Not provided'; p.access=request.form.get('access','free'); p.status=request.form.get('status','upcoming'); p.notes=request.form.get('notes','').strip(); p.published=request.form.get('published')=='on'; db.session.commit(); flash('Prediction updated.','success'); return redirect(url_for('admin'))
    return render_template('prediction_form.html',prediction=p)
@app.post('/admin/predictions/<int:prediction_id>/delete')
@admin_required
def delete_prediction(prediction_id):
    p=db.get_or_404(Prediction,prediction_id); db.session.delete(p); db.session.commit(); flash('Prediction deleted.','success'); return redirect(url_for('admin'))
def migrate_schema():
    insp=db.inspect(db.engine)
    if 'user' not in insp.get_table_names(): db.create_all(); return
    cols={c['name'] for c in insp.get_columns('user')}
    with db.engine.begin() as conn:
        if 'email' not in cols: conn.exec_driver_sql('ALTER TABLE user ADD COLUMN email VARCHAR(255)')
        if 'full_name' not in cols: conn.exec_driver_sql('ALTER TABLE user ADD COLUMN full_name VARCHAR(160)')
    db.create_all()
@app.cli.command('init-db')
def init_db():
    migrate_schema(); username=os.environ.get('ADMIN_USERNAME','admin'); password=os.environ.get('ADMIN_PASSWORD')
    if not password: print('Set ADMIN_PASSWORD before creating admin.'); return
    u=User.query.filter_by(username=username).first()
    if not u:
        u=User(username=username,role='admin'); u.set_password(password); db.session.add(u); db.session.commit(); print(f'Admin {username} created.')
    else: print(f'Admin {username} already exists; password and role unchanged.')
with app.app_context(): migrate_schema()
if __name__=='__main__': app.run(debug=os.environ.get('FLASK_DEBUG')=='1')
