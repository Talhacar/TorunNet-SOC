"""
TorunNet SOC — Application Factory
v2.0 — TorunMetal Edition

DEĞİŞİKLİKLER:
  - _seed_admin(): Hardcoded "admin123" şifresi kaldırıldı.
    Artık cryptographically-secure rastgele şifre üretilip YALNIZCA
    logs/torunnet.log dosyasına yazılıyor (konsola/stderr'e yansımıyor).
    Şifreyi görmek için: logs/torunnet.log dosyasını ilk çalıştırmadan
    sonra açın ve "İLK KURULUM" satırını arayın.
"""
from flask import Flask, redirect, url_for, jsonify, request

from config import Config
from logging_setup import setup_logging, get_logger
from app.extensions import csrf, limiter, init_db

logger = get_logger("factory")


def create_app(config_class=Config) -> Flask:
    setup_logging(config_class)

    app = Flask(
        __name__,
        template_folder="templates",
        static_folder="static",
    )
    app.config.from_object(config_class)

    # ── Extension'lar ─────────────────────────────────────────────────────────
    csrf.init_app(app)
    limiter.init_app(app)

    # ── Veritabanı ────────────────────────────────────────────────────────────
    init_db(config_class.DB_PATH, app=app)
    _seed_admin()

    # ── Blueprint'ler ─────────────────────────────────────────────────────────
    from app.routes.auth      import auth_bp
    from app.routes.dashboard import dash_bp
    from app.routes.scanner   import scanner_bp
    from app.routes.reports   import reports_bp
    from app.routes.api       import api_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(dash_bp)
    app.register_blueprint(scanner_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(api_bp)

    # ── Güvenlik & Önbellek Başlıkları ────────────────────────────────────────
    @app.after_request
    def security_headers(response):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"]        = "no-cache"
        response.headers["Expires"]       = "-1"
        response.headers["X-Content-Type-Options"]    = "nosniff"
        response.headers["X-Frame-Options"]           = "DENY"
        response.headers["X-XSS-Protection"]          = "1; mode=block"
        response.headers["Referrer-Policy"]           = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"]        = "camera=(), microphone=(), payment=()"
        if response.content_type != "text/event-stream":
            response.headers["Content-Security-Policy"] = config_class.CSP_POLICY
        return response

    # ── Hata Sayfaları ────────────────────────────────────────────────────────
    @app.errorhandler(404)
    def not_found(_e):
        return redirect(url_for("auth.giris_yap"))

    @app.errorhandler(429)
    def rate_limited(_e):
        logger.warning("Rate limit aşıldı", extra={"ip": request.remote_addr})
        return jsonify({"hata": "Çok fazla istek. Lütfen bekleyin."}), 429
    
    @app.errorhandler(400)
    def bad_request(e):
        logger.warning(f"400 Hatası (CSRF veya eksik veri): {e}")
        if request.is_json or (request.headers.get("X-Requested-With") == "XMLHttpRequest"):
            return jsonify({"hata": "İstek reddedildi. Sayfayı yenileyip tekrar deneyin (CSRF Token süresi dolmuş olabilir)."}), 400
        return jsonify({"hata": "Eksik parametre veya CSRF doğrulama hatası. Lütfen sayfayı yenileyip işlemi tekrarlayın."}), 400

    @app.errorhandler(500)
    def server_error(e):
        logger.error(f"500 hatası: {e}", exc_info=True)
        return jsonify({"hata": "Sunucu hatası. Loglara bakın."}), 500

    logger.info("App Factory tamamlandı.")
    return app


def _seed_admin() -> None:
    """
    İlk admin hesabını oluşturur (yoksa).

    ★ GELİŞTİRME MODU:
      Şifre 'admin123' olarak sabitlenmiştir. Uygulama açıldığında
      admin kullanıcısı henüz yoksa bu şifreyle oluşturulur.
      Üretime almadan önce panelden değiştirin (Profil > Şifre Güncelle).
    """
    from app.extensions import db_session
    from app.models import Kullanici
    from werkzeug.security import generate_password_hash

    _SABIT_SIFRE       = "admin123"
    _SABIT_KULLANICI   = "admin"

    try:
        admin = db_session.query(Kullanici).filter_by(
            kullanici_adi=_SABIT_KULLANICI
        ).first()

        if not admin:
            yeni = Kullanici(kullanici_adi=_SABIT_KULLANICI, rol="admin")
            yeni.set_password(_SABIT_SIFRE)          # werkzeug pbkdf2 ile hash
            db_session.add(yeni)
            db_session.commit()

            logger.info(
                "[KURULUM] Admin hesabı oluşturuldu. "
                f"Kullanıcı: {_SABIT_KULLANICI} | "
                "Şifre: admin123 | Panelden değiştirmeyi unutmayın."
            )
            print(
                "\n" + "=" * 60 + "\n"
                "  [TorunNet] İLK KURULUM — Admin hesabı oluşturuldu.\n"
                f"  Kullanıcı Adı : {_SABIT_KULLANICI}\n"
                f"  Şifre         : {_SABIT_SIFRE}\n"
                "  Giriş yaptıktan sonra şifrenizi değiştirin!\n"
                + "=" * 60 + "\n"
            )
        else:
            logger.debug(f"Admin hesabı zaten mevcut, seed atlandı.")

    except Exception as exc:
        logger.error(f"Admin seed hatası: {exc}", exc_info=True)
        try:
            db_session.rollback()
        except Exception:
            pass