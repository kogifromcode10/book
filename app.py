from flask import Flask, render_template, request, redirect, session, send_file, abort
import os
import io
import mimetypes
import libsql
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)

# --------------------------------------------------
# 기본 설정
# --------------------------------------------------

# Turso에는 이미지 파일의 바이너리 데이터(BLOB)를 직접 저장합니다.
# 따라서 static/uploads 폴더는 더 이상 이미지 저장에 사용하지 않습니다.

TURSO_DATABASE_URL = os.getenv("TURSO_DATABASE_URL")
TURSO_AUTH_TOKEN = os.getenv("TURSO_AUTH_TOKEN")

app.secret_key = os.getenv("FLASK_SECRET_KEY", "change-this-secret-key")

# 이미지 업로드 제한: 이미지 한 개당 최대 8MB
MAX_IMAGE_SIZE = 8 * 1024 * 1024
app.config["MAX_CONTENT_LENGTH"] = MAX_IMAGE_SIZE

ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp"}


# --------------------------------------------------
# Turso DB 호환 클래스
# --------------------------------------------------

class DBRow(dict):
    def __init__(self, columns, values):
        super().__init__(zip(columns, values))
        self._values = tuple(values)

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._values[key]
        return super().__getitem__(key)


class DBCursor:
    def __init__(self, cursor):
        self.cursor = cursor

    def _convert(self, row):
        if row is None:
            return None
        columns = [column[0] for column in (self.cursor.description or [])]
        return DBRow(columns, row)

    def fetchone(self):
        return self._convert(self.cursor.fetchone())

    def fetchall(self):
        return [self._convert(row) for row in self.cursor.fetchall()]


class DBConnection:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, sql, parameters=()):
        return DBCursor(self.connection.execute(sql, parameters))

    def commit(self):
        self.connection.commit()

    def close(self):
        self.connection.close()


def get_db():
    if not TURSO_DATABASE_URL or not TURSO_AUTH_TOKEN:
        raise RuntimeError(
            "TURSO_DATABASE_URL과 TURSO_AUTH_TOKEN 환경변수를 설정해야 합니다."
        )

    conn = libsql.connect(
        database=TURSO_DATABASE_URL,
        auth_token=TURSO_AUTH_TOKEN
    )
    return DBConnection(conn)


# --------------------------------------------------
# DB 초기화 및 기존 테이블 마이그레이션
# --------------------------------------------------

def init_db():
    conn = get_db()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT,
            password TEXT
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS novels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            title TEXT,
            description TEXT
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS episodes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            novel_id INTEGER,
            number INTEGER,
            title TEXT,
            content TEXT
        )
    """)

    # 새 설치에서는 이미지 BLOB 테이블로 생성됩니다.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS images (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            novel_id INTEGER,
            filename TEXT,
            mime_type TEXT,
            image_data BLOB
        )
    """)

    # 기존 images 테이블이 filename까지만 가지고 있는 경우
    # 빠진 컬럼을 추가하여 기존 DB를 자동으로 업그레이드합니다.
    columns = conn.execute("PRAGMA table_info(images)").fetchall()
    existing_columns = {column["name"] for column in columns}

    if "mime_type" not in existing_columns:
        conn.execute("ALTER TABLE images ADD COLUMN mime_type TEXT")

    if "image_data" not in existing_columns:
        conn.execute("ALTER TABLE images ADD COLUMN image_data BLOB")

    conn.commit()
    conn.close()


init_db()


# --------------------------------------------------
# 메인 페이지
# --------------------------------------------------

@app.route("/")
def index():
    conn = get_db()

    novels = conn.execute("""
        SELECT novels.id, novels.title, users.username
        FROM novels
        JOIN users ON novels.user_id = users.id
        ORDER BY novels.id DESC
    """).fetchall()

    result = []

    for n in novels:
        count = conn.execute(
            "SELECT COUNT(*) FROM episodes WHERE novel_id = ?",
            (n["id"],)
        ).fetchone()[0]

        result.append({
            "id": n["id"],
            "title": n["title"],
            "username": n["username"],
            "count": count
        })

    conn.close()

    return render_template(
        "index.html",
        novels=result,
        username=session.get("username")
    )


# --------------------------------------------------
# 회원가입
# --------------------------------------------------

@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"]
        password2 = request.form["password2"]

        if username == "" or password == "":
            return render_template(
                "signup.html",
                error="빈칸이 있어요",
                username=session.get("username")
            )

        if password != password2:
            return render_template(
                "signup.html",
                error="비밀번호가 달라요",
                username=session.get("username")
            )

        conn = get_db()

        old = conn.execute(
            "SELECT * FROM users WHERE username = ?",
            (username,)
        ).fetchone()

        if old:
            conn.close()
            return render_template(
                "signup.html",
                error="이미 있는 아이디에요",
                username=session.get("username")
            )

        conn.execute(
            "INSERT INTO users (username, password) VALUES (?, ?)",
            (username, generate_password_hash(password))
        )

        conn.commit()
        conn.close()

        return redirect("/login")

    return render_template(
        "signup.html",
        error=None,
        username=session.get("username")
    )


# --------------------------------------------------
# 로그인
# --------------------------------------------------

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]

        conn = get_db()

        user = conn.execute(
            "SELECT * FROM users WHERE username = ?",
            (username,)
        ).fetchone()

        conn.close()

        if user and check_password_hash(user["password"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            return redirect("/my")

        return render_template(
            "login.html",
            error="아이디나 비밀번호가 틀렸어요",
            username=session.get("username")
        )

    return render_template(
        "login.html",
        error=None,
        username=session.get("username")
    )


# --------------------------------------------------
# 로그아웃
# --------------------------------------------------

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")


# --------------------------------------------------
# 작품 페이지
# --------------------------------------------------

@app.route("/novel/<int:novel_id>")
def novel_page(novel_id):
    conn = get_db()

    novel = conn.execute("""
        SELECT novels.*, users.username
        FROM novels
        JOIN users ON novels.user_id = users.id
        WHERE novels.id = ?
    """, (novel_id,)).fetchone()

    if novel is None:
        conn.close()
        return "작품이 없어요", 404

    episodes = conn.execute(
        "SELECT * FROM episodes WHERE novel_id = ? ORDER BY number",
        (novel_id,)
    ).fetchall()

    conn.close()

    is_owner = session.get("user_id") == novel["user_id"]

    return render_template(
        "novel.html",
        novel=novel,
        episodes=episodes,
        is_owner=is_owner,
        username=session.get("username")
    )


# --------------------------------------------------
# 이미지 제공
# --------------------------------------------------

@app.route("/image/<int:novel_id>/<path:filename>")
def serve_image(novel_id, filename):
    """
    Turso의 images.image_data(BLOB)를 읽어 브라우저에 이미지로 전달합니다.
    예: /image/1/cover.png
    """
    conn = get_db()

    image = conn.execute("""
        SELECT mime_type, image_data
        FROM images
        WHERE novel_id = ? AND filename = ?
    """, (novel_id, filename)).fetchone()

    conn.close()

    if image is None or image["image_data"] is None:
        abort(404)

    mime_type = image["mime_type"] or mimetypes.guess_type(filename)[0]
    if not mime_type or not mime_type.startswith("image/"):
        mime_type = "application/octet-stream"

    return send_file(
        io.BytesIO(image["image_data"]),
        mimetype=mime_type,
        download_name=filename,
        max_age=3600
    )


# --------------------------------------------------
# 소설 읽기
# --------------------------------------------------

@app.route("/read/<int:novel_id>/<int:number>")
def read(novel_id, number):
    conn = get_db()

    novel = conn.execute(
        "SELECT * FROM novels WHERE id = ?",
        (novel_id,)
    ).fetchone()

    ep = conn.execute(
        "SELECT * FROM episodes WHERE novel_id = ? AND number = ?",
        (novel_id, number)
    ).fetchone()

    if novel is None or ep is None:
        conn.close()
        return "없는 회차에요", 404

    prev_ep = conn.execute("""
        SELECT number FROM episodes
        WHERE novel_id = ? AND number < ?
        ORDER BY number DESC
        LIMIT 1
    """, (novel_id, number)).fetchone()

    next_ep = conn.execute("""
        SELECT number FROM episodes
        WHERE novel_id = ? AND number > ?
        ORDER BY number
        LIMIT 1
    """, (novel_id, number)).fetchone()

    conn.close()

    lines = ep["content"].split("\n")
    paragraphs = []

    for line in lines:
        line = line.strip()

        if line == "":
            continue

        # 마크다운 이미지 문법: ![설명](파일이름)
        if line.startswith("![") and line.endswith(")") and "](" in line:
            filename = line.split("](", 1)[1][:-1].strip()

            # DB에 저장된 파일명과 일치하는 이미지 경로를 만듭니다.
            paragraphs.append({
                "type": "img",
                "src": "/image/" + str(novel_id) + "/" + filename
            })

        elif line == "***" or line == "---":
            paragraphs.append({"type": "hr"})

        else:
            paragraphs.append({"type": "text", "text": line})

    return render_template(
        "read.html",
        novel=novel,
        ep=ep,
        paragraphs=paragraphs,
        prev_ep=prev_ep,
        next_ep=next_ep,
        username=session.get("username")
    )


# --------------------------------------------------
# 내 작품 관리
# --------------------------------------------------

@app.route("/my")
def my_novels():
    if "user_id" not in session:
        return redirect("/login")

    conn = get_db()

    novels = conn.execute(
        "SELECT * FROM novels WHERE user_id = ? ORDER BY id DESC",
        (session["user_id"],)
    ).fetchall()

    conn.close()

    return render_template(
        "my_novels.html",
        novels=novels,
        username=session.get("username")
    )


# --------------------------------------------------
# 작품 생성
# --------------------------------------------------

@app.route("/my/create", methods=["POST"])
def create_novel():
    if "user_id" not in session:
        return redirect("/login")

    title = request.form["title"].strip()
    description = request.form["description"]

    if title == "":
        return redirect("/my")

    conn = get_db()

    conn.execute(
        "INSERT INTO novels (user_id, title, description) VALUES (?, ?, ?)",
        (session["user_id"], title, description)
    )

    conn.commit()
    conn.close()

    return redirect("/my")


# --------------------------------------------------
# 작품 관리 페이지
# --------------------------------------------------

@app.route("/my/novel/<int:novel_id>")
def manage_novel(novel_id):
    if "user_id" not in session:
        return redirect("/login")

    conn = get_db()

    novel = conn.execute(
        "SELECT * FROM novels WHERE id = ? AND user_id = ?",
        (novel_id, session["user_id"])
    ).fetchone()

    if novel is None:
        conn.close()
        return "내 작품이 아니에요", 403

    episodes = conn.execute(
        "SELECT * FROM episodes WHERE novel_id = ? ORDER BY number",
        (novel_id,)
    ).fetchall()

    images = conn.execute(
        "SELECT id, novel_id, filename, mime_type FROM images WHERE novel_id = ?",
        (novel_id,)
    ).fetchall()

    conn.close()

    return render_template(
        "manage_novel.html",
        novel=novel,
        episodes=episodes,
        images=images,
        username=session.get("username")
    )


# --------------------------------------------------
# 작품 정보 수정
# --------------------------------------------------

@app.route("/my/novel/<int:novel_id>/update", methods=["POST"])
def update_novel(novel_id):
    if "user_id" not in session:
        return redirect("/login")

    conn = get_db()

    novel = conn.execute(
        "SELECT * FROM novels WHERE id = ? AND user_id = ?",
        (novel_id, session["user_id"])
    ).fetchone()

    if novel is None:
        conn.close()
        return "내 작품이 아니에요", 403

    conn.execute(
        "UPDATE novels SET title = ?, description = ? WHERE id = ?",
        (request.form["title"], request.form["description"], novel_id)
    )

    conn.commit()
    conn.close()

    return redirect("/my/novel/" + str(novel_id))


# --------------------------------------------------
# 작품 삭제
# --------------------------------------------------

@app.route("/my/novel/<int:novel_id>/delete", methods=["POST"])
def delete_novel(novel_id):
    if "user_id" not in session:
        return redirect("/login")

    conn = get_db()

    novel = conn.execute(
        "SELECT * FROM novels WHERE id = ? AND user_id = ?",
        (novel_id, session["user_id"])
    ).fetchone()

    if novel is None:
        conn.close()
        return "내 작품이 아니에요", 403

    conn.execute("DELETE FROM episodes WHERE novel_id = ?", (novel_id,))
    conn.execute("DELETE FROM images WHERE novel_id = ?", (novel_id,))
    conn.execute("DELETE FROM novels WHERE id = ?", (novel_id,))

    conn.commit()
    conn.close()

    return redirect("/my")


# --------------------------------------------------
# 새 회차 작성
# --------------------------------------------------

@app.route("/my/novel/<int:novel_id>/new", methods=["GET", "POST"])
def new_episode(novel_id):
    if "user_id" not in session:
        return redirect("/login")

    conn = get_db()

    novel = conn.execute(
        "SELECT * FROM novels WHERE id = ? AND user_id = ?",
        (novel_id, session["user_id"])
    ).fetchone()

    if novel is None:
        conn.close()
        return "내 작품이 아니에요", 403

    if request.method == "POST":
        title = request.form["title"]
        content = request.form["content"]

        if title == "" or content == "":
            images = conn.execute(
                "SELECT id, novel_id, filename, mime_type FROM images WHERE novel_id = ?",
                (novel_id,)
            ).fetchall()

            conn.close()

            return render_template(
                "edit_episode.html",
                novel=novel,
                ep=None,
                images=images,
                error="제목이랑 내용을 써주세요",
                username=session.get("username")
            )

        last = conn.execute(
            "SELECT MAX(number) FROM episodes WHERE novel_id = ?",
            (novel_id,)
        ).fetchone()[0]

        if last is None:
            last = 0

        conn.execute(
            "INSERT INTO episodes (novel_id, number, title, content) VALUES (?, ?, ?, ?)",
            (novel_id, last + 1, title, content)
        )

        conn.commit()
        conn.close()

        return redirect("/my/novel/" + str(novel_id))

    images = conn.execute(
        "SELECT id, novel_id, filename, mime_type FROM images WHERE novel_id = ?",
        (novel_id,)
    ).fetchall()

    conn.close()

    return render_template(
        "edit_episode.html",
        novel=novel,
        ep=None,
        images=images,
        error=None,
        username=session.get("username")
    )


# --------------------------------------------------
# 회차 수정
# --------------------------------------------------

@app.route("/my/novel/<int:novel_id>/edit/<int:number>", methods=["GET", "POST"])
def edit_episode(novel_id, number):
    if "user_id" not in session:
        return redirect("/login")

    conn = get_db()

    novel = conn.execute(
        "SELECT * FROM novels WHERE id = ? AND user_id = ?",
        (novel_id, session["user_id"])
    ).fetchone()

    if novel is None:
        conn.close()
        return "내 작품이 아니에요", 403

    ep = conn.execute(
        "SELECT * FROM episodes WHERE novel_id = ? AND number = ?",
        (novel_id, number)
    ).fetchone()

    if ep is None:
        conn.close()
        return "회차가 없어요", 404

    if request.method == "POST":
        conn.execute("""
            UPDATE episodes
            SET title = ?, content = ?
            WHERE novel_id = ? AND number = ?
        """, (request.form["title"], request.form["content"], novel_id, number))

        conn.commit()
        conn.close()

        return redirect("/my/novel/" + str(novel_id))

    images = conn.execute(
        "SELECT id, novel_id, filename, mime_type FROM images WHERE novel_id = ?",
        (novel_id,)
    ).fetchall()

    conn.close()

    return render_template(
        "edit_episode.html",
        novel=novel,
        ep=ep,
        images=images,
        error=None,
        username=session.get("username")
    )


# --------------------------------------------------
# 회차 삭제
# --------------------------------------------------

@app.route("/my/novel/<int:novel_id>/delete_episode/<int:number>", methods=["POST"])
def delete_episode(novel_id, number):
    if "user_id" not in session:
        return redirect("/login")

    conn = get_db()

    novel = conn.execute(
        "SELECT * FROM novels WHERE id = ? AND user_id = ?",
        (novel_id, session["user_id"])
    ).fetchone()

    if novel is None:
        conn.close()
        return "내 작품이 아니에요", 403

    conn.execute(
        "DELETE FROM episodes WHERE novel_id = ? AND number = ?",
        (novel_id, number)
    )

    conn.commit()
    conn.close()

    return redirect("/my/novel/" + str(novel_id))


# --------------------------------------------------
# TXT 파일 업로드
# --------------------------------------------------

@app.route("/my/novel/<int:novel_id>/upload", methods=["POST"])
def upload_txt(novel_id):
    if "user_id" not in session:
        return redirect("/login")

    conn = get_db()

    novel = conn.execute(
        "SELECT * FROM novels WHERE id = ? AND user_id = ?",
        (novel_id, session["user_id"])
    ).fetchone()

    if novel is None:
        conn.close()
        return "내 작품이 아니에요", 403

    files = request.files.getlist("files")

    for f in files:
        if f.filename == "":
            continue

        if not f.filename.lower().endswith(".txt"):
            continue

        data = f.read()

        try:
            content_text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            try:
                content_text = data.decode("cp949")
            except UnicodeDecodeError:
                continue

        lines = content_text.splitlines()

        if not lines:
            continue

        title = lines[0].strip()
        content = "\n".join(lines[1:])

        if title == "":
            continue

        last = conn.execute(
            "SELECT MAX(number) FROM episodes WHERE novel_id = ?",
            (novel_id,)
        ).fetchone()[0]

        if last is None:
            last = 0

        conn.execute(
            "INSERT INTO episodes (novel_id, number, title, content) VALUES (?, ?, ?, ?)",
            (novel_id, last + 1, title, content)
        )

    conn.commit()
    conn.close()

    return redirect("/my/novel/" + str(novel_id))


# --------------------------------------------------
# 이미지 업로드: 이미지 데이터를 Turso BLOB에 저장
# --------------------------------------------------

@app.route("/my/novel/<int:novel_id>/upload_image", methods=["POST"])
def upload_image(novel_id):
    if "user_id" not in session:
        return redirect("/login")

    conn = get_db()

    novel = conn.execute(
        "SELECT * FROM novels WHERE id = ? AND user_id = ?",
        (novel_id, session["user_id"])
    ).fetchone()

    if novel is None:
        conn.close()
        return "내 작품이 아니에요", 403

    files = request.files.getlist("images")

    for f in files:
        if not f or f.filename == "":
            continue

        filename = secure_filename(f.filename)

        if not filename:
            continue

        extension = os.path.splitext(filename)[1].lower()

        if extension not in ALLOWED_EXTENSIONS:
            continue

        image_data = f.read()

        if not image_data:
            continue

        if len(image_data) > MAX_IMAGE_SIZE:
            continue

        # 브라우저가 보내는 MIME 타입을 우선 사용하되,
        # image/*가 아니면 확장자로 추정합니다.
        mime_type = f.mimetype or mimetypes.guess_type(filename)[0]

        if not mime_type or not mime_type.startswith("image/"):
            mime_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"

        # 같은 작품에 같은 파일명이 있으면 기존 이미지를 교체합니다.
        old = conn.execute(
            "SELECT id FROM images WHERE novel_id = ? AND filename = ?",
            (novel_id, filename)
        ).fetchone()

        if old:
            conn.execute("""
                UPDATE images
                SET mime_type = ?, image_data = ?
                WHERE id = ?
            """, (mime_type, image_data, old["id"]))
        else:
            conn.execute("""
                INSERT INTO images (novel_id, filename, mime_type, image_data)
                VALUES (?, ?, ?, ?)
            """, (novel_id, filename, mime_type, image_data))

    conn.commit()
    conn.close()

    return redirect("/my/novel/" + str(novel_id))


# --------------------------------------------------
# 이미지 삭제: Turso의 BLOB 데이터 삭제
# --------------------------------------------------

@app.route("/my/novel/<int:novel_id>/delete_image/<int:image_id>", methods=["POST"])
def delete_image(novel_id, image_id):
    if "user_id" not in session:
        return redirect("/login")

    conn = get_db()

    novel = conn.execute(
        "SELECT * FROM novels WHERE id = ? AND user_id = ?",
        (novel_id, session["user_id"])
    ).fetchone()

    if novel is None:
        conn.close()
        return "내 작품이 아니에요", 403

    conn.execute(
        "DELETE FROM images WHERE id = ? AND novel_id = ?",
        (image_id, novel_id)
    )

    conn.commit()
    conn.close()

    return redirect("/my/novel/" + str(novel_id))


# --------------------------------------------------
# 업로드 용량 초과 처리
# --------------------------------------------------

@app.errorhandler(413)
def file_too_large(error):
    return "업로드 용량이 너무 큽니다. 이미지 한 개당 최대 8MB까지 업로드할 수 있어요.", 413


# --------------------------------------------------
# 실행
# --------------------------------------------------

if __name__ == "__main__":
    app.run(debug=True)
