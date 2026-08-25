import os
import sqlite3
from pathlib import Path

import streamlit as st
from google import genai

# =========================================================
# CONFIGURATION
# =========================================================

st.set_page_config(
    page_title="Adaptive Learning Pemrograman Dasar",
    page_icon="💻",
    layout="wide",
)

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "adaptive_learningv2.db"

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.6-flash")

client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None


# =========================================================
# DATABASE
# =========================================================

def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def table_columns(cur, table_name):
    return {
        row["name"]
        for row in cur.execute(
            f"PRAGMA table_info({table_name})"
        ).fetchall()
    }


def init_database():
    conn = get_connection()
    cur = conn.cursor()

    # Metadata aplikasi: mencegah soal demo muncul kembali setelah pengguna menghapusnya.
    cur.execute("""
        CREATE TABLE IF NOT EXISTS app_meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
    """)

    # -----------------------------------------------------
    # USERS
    # -----------------------------------------------------
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('guru', 'siswa')),
            full_name TEXT NOT NULL
        )
    """)

    if "active" not in table_columns(cur, "users"):
        cur.execute(
            "ALTER TABLE users ADD COLUMN active INTEGER DEFAULT 1"
        )

    # -----------------------------------------------------
    # COMPETENCIES
    # -----------------------------------------------------
    cur.execute("""
        CREATE TABLE IF NOT EXISTS competencies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            description TEXT DEFAULT ''
        )
    """)

    if "active" not in table_columns(cur, "competencies"):
        cur.execute(
            "ALTER TABLE competencies ADD COLUMN active INTEGER DEFAULT 1"
        )

    # Kompetensi awal.
    default_competencies = [
        ("Variabel & Tipe Data", "Konsep variabel dan tipe data dasar Python."),
        ("Percabangan", "Pengambilan keputusan menggunakan if dan else."),
        ("Perulangan", "Pengulangan proses menggunakan for dan while."),
        ("List", "Struktur data list dan pengolahan elemen."),
        ("Fungsi", "Pembuatan dan penggunaan fungsi Python."),
    ]

    cur.executemany(
        """
        INSERT OR IGNORE INTO competencies
        (name, description)
        VALUES (?, ?)
        """,
        default_competencies,
    )

    # -----------------------------------------------------
    # QUESTIONS
    # -----------------------------------------------------
    # Versi sebelumnya menyimpan nama kompetensi langsung di kolom
    # "competency". Versi final menggunakan competency_id.
    # Bagian ini melakukan migrasi otomatis agar soal lama tidak hilang.
    cur.execute("""
        CREATE TABLE IF NOT EXISTS questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            competency_id INTEGER NOT NULL,
            question TEXT NOT NULL,
            option_a TEXT NOT NULL,
            option_b TEXT NOT NULL,
            option_c TEXT NOT NULL,
            option_d TEXT NOT NULL,
            correct_answer TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (competency_id) REFERENCES competencies(id)
        )
    """)

    question_columns = table_columns(cur, "questions")

    if "competency_id" not in question_columns:
        # Tabel lama diganti nama sementara.
        cur.execute(
            "ALTER TABLE questions RENAME TO questions_old"
        )

        cur.execute("""
            CREATE TABLE questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                competency_id INTEGER NOT NULL,
                question TEXT NOT NULL,
                option_a TEXT NOT NULL,
                option_b TEXT NOT NULL,
                option_c TEXT NOT NULL,
                option_d TEXT NOT NULL,
                correct_answer TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (competency_id) REFERENCES competencies(id)
            )
        """)

        old_rows = cur.execute("""
            SELECT
                id,
                competency,
                question,
                option_a,
                option_b,
                option_c,
                option_d,
                correct_answer,
                created_at
            FROM questions_old
            ORDER BY id
        """).fetchall()

        competency_map = {
            row["name"]: row["id"]
            for row in cur.execute(
                "SELECT id, name FROM competencies"
            ).fetchall()
        }

        for row in old_rows:
            competency_name = row["competency"]

            if competency_name not in competency_map:
                cur.execute(
                    """
                    INSERT INTO competencies
                    (name, description)
                    VALUES (?, ?)
                    """,
                    (
                        competency_name,
                        "Kompetensi yang dimigrasikan dari database sebelumnya.",
                    ),
                )
                competency_map[competency_name] = cur.lastrowid

            cur.execute(
                """
                INSERT INTO questions
                (
                    id,
                    competency_id,
                    question,
                    option_a,
                    option_b,
                    option_c,
                    option_d,
                    correct_answer,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row["id"],
                    competency_map[competency_name],
                    row["question"],
                    row["option_a"],
                    row["option_b"],
                    row["option_c"],
                    row["option_d"],
                    row["correct_answer"],
                    row["created_at"],
                ),
            )

        cur.execute("DROP TABLE questions_old")

    # -----------------------------------------------------
    # RESULTS
    # -----------------------------------------------------
    cur.execute("""
        CREATE TABLE IF NOT EXISTS results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            total_score INTEGER NOT NULL,
            total_questions INTEGER NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (student_id) REFERENCES users(id)
        )
    """)

    # -----------------------------------------------------
    # RESULT DETAILS
    # -----------------------------------------------------
    cur.execute("""
        CREATE TABLE IF NOT EXISTS result_details (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            result_id INTEGER NOT NULL,
            competency_id INTEGER NOT NULL,
            score INTEGER NOT NULL,
            FOREIGN KEY (result_id) REFERENCES results(id),
            FOREIGN KEY (competency_id) REFERENCES competencies(id)
        )
    """)

    result_detail_columns = table_columns(
        cur,
        "result_details",
    )

    # Database versi sebelumnya memakai kolom "competency" berupa teks.
    # Migrasikan agar hasil lama tetap dapat dibaca.
    if (
        "competency_id" not in result_detail_columns
        and "competency" in result_detail_columns
    ):
        cur.execute(
            "ALTER TABLE result_details RENAME TO result_details_old"
        )

        cur.execute("""
            CREATE TABLE result_details (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                result_id INTEGER NOT NULL,
                competency_id INTEGER NOT NULL,
                score INTEGER NOT NULL,
                FOREIGN KEY (result_id) REFERENCES results(id),
                FOREIGN KEY (competency_id) REFERENCES competencies(id)
            )
        """)

        old_details = cur.execute("""
            SELECT
                id,
                result_id,
                competency,
                score
            FROM result_details_old
            ORDER BY id
        """).fetchall()

        competency_map = {
            row["name"]: row["id"]
            for row in cur.execute(
                "SELECT id, name FROM competencies"
            ).fetchall()
        }

        for row in old_details:
            competency_name = row["competency"]

            if competency_name not in competency_map:
                cur.execute(
                    """
                    INSERT INTO competencies
                    (name, description)
                    VALUES (?, ?)
                    """,
                    (
                        competency_name,
                        "Kompetensi yang dimigrasikan dari hasil sebelumnya.",
                    ),
                )
                competency_map[competency_name] = cur.lastrowid

            cur.execute(
                """
                INSERT INTO result_details
                (id, result_id, competency_id, score)
                VALUES (?, ?, ?, ?)
                """,
                (
                    row["id"],
                    row["result_id"],
                    competency_map[competency_name],
                    row["score"],
                ),
            )

        cur.execute("DROP TABLE result_details_old")

    # -----------------------------------------------------
    # AKUN DEMO
    # -----------------------------------------------------
    cur.execute(
        """
        INSERT OR IGNORE INTO users
        (username, password, role, full_name, active)
        VALUES (?, ?, ?, ?, 1)
        """,
        ("guru", "12345", "guru", "Guru / Pembimbing"),
    )

    cur.execute(
        """
        INSERT OR IGNORE INTO users
        (username, password, role, full_name, active)
        VALUES (?, ?, ?, ?, 1)
        """,
        ("siswa", "12345", "siswa", "Mahasiswa Demo"),
    )

    # -----------------------------------------------------
    # SOAL AWAL
    # -----------------------------------------------------
    cur.execute("SELECT COUNT(*) AS total FROM questions")
    question_count = cur.fetchone()["total"]

    seeded_marker = cur.execute(
        "SELECT value FROM app_meta WHERE key = ?",
        ("default_questions_seeded",),
    ).fetchone()

    if question_count == 0 and seeded_marker is None:

        competency_map = {
            row["name"]: row["id"]
            for row in cur.execute(
                "SELECT id, name FROM competencies"
            ).fetchall()
        }

        default_questions = [
            (
                "Variabel & Tipe Data",
                'Perhatikan kode berikut:\n\nnama = "Budi"\n\nTipe data dari variabel nama adalah ...',
                "Integer",
                "Float",
                "String",
                "Boolean",
                "String",
            ),
            (
                "Variabel & Tipe Data",
                "Apa output dari kode berikut?\n\nx = 10\ny = 5\nprint(x + y)",
                "5",
                "10",
                "15",
                "50",
                "15",
            ),
            (
                "Percabangan",
                "Perintah yang digunakan untuk membuat kondisi dalam Python adalah ...",
                "for",
                "if",
                "def",
                "print",
                "if",
            ),
            (
                "Percabangan",
                "Jika nilai = 80 dan terdapat kondisi nilai >= 75, maka hasilnya adalah ...",
                "Lulus",
                "Tidak Lulus",
                "80",
                "Error",
                "Lulus",
            ),
            (
                "Perulangan",
                "Perintah yang dapat digunakan untuk melakukan perulangan adalah ...",
                "if",
                "for",
                "def",
                "return",
                "for",
            ),
            (
                "Perulangan",
                "Berapa kali print() dijalankan?\n\nfor i in range(3):\n    print(i)",
                "2 kali",
                "3 kali",
                "4 kali",
                "5 kali",
                "3 kali",
            ),
            (
                "List",
                "Manakah yang merupakan List dalam Python?",
                'nama = "Andi"',
                "nilai = 80",
                "nilai = [80, 90, 70]",
                "nilai = True",
                "nilai = [80, 90, 70]",
            ),
            (
                "List",
                'Apa output dari kode berikut?\n\nbuah = ["Apel", "Mangga", "Jeruk"]\nprint(buah[0])',
                "Apel",
                "Mangga",
                "Jeruk",
                "Error",
                "Apel",
            ),
            (
                "Fungsi",
                "Keyword yang digunakan untuk membuat fungsi dalam Python adalah ...",
                "function",
                "func",
                "def",
                "method",
                "def",
            ),
            (
                "Fungsi",
                "Apa output dari kode berikut?\n\ndef tambah(a, b):\n    return a + b\n\nprint(tambah(2, 3))",
                "2",
                "3",
                "5",
                "6",
                "5",
            ),
        ]

        cur.executemany(
            """
            INSERT INTO questions
            (
                competency_id,
                question,
                option_a,
                option_b,
                option_c,
                option_d,
                correct_answer
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    competency_map[topic],
                    question,
                    a,
                    b,
                    c,
                    d,
                    answer,
                )
                for topic, question, a, b, c, d, answer
                in default_questions
            ],
        )

        cur.execute(
            "INSERT OR REPLACE INTO app_meta (key, value) VALUES (?, ?)",
            ("default_questions_seeded", "1"),
        )

    conn.commit()
    conn.close()


init_database()


# =========================================================
# SESSION STATE
# =========================================================

if "page" not in st.session_state:
    st.session_state.page = "landing"

if "role" not in st.session_state:
    st.session_state.role = None

if "logged_in" not in st.session_state:
    st.session_state.logged_in = False

if "user_id" not in st.session_state:
    st.session_state.user_id = None

if "username" not in st.session_state:
    st.session_state.username = ""

if "full_name" not in st.session_state:
    st.session_state.full_name = ""

if "last_ai_answer" not in st.session_state:
    st.session_state.last_ai_answer = ""

if "editing_question_id" not in st.session_state:
    st.session_state.editing_question_id = None

if "confirm_delete_student_id" not in st.session_state:
    st.session_state.confirm_delete_student_id = None

if "confirm_delete_competency_id" not in st.session_state:
    st.session_state.confirm_delete_competency_id = None

if "pending_toast" not in st.session_state:
    st.session_state.pending_toast = None

if "add_question_form_version" not in st.session_state:
    st.session_state.add_question_form_version = 0

if "add_competency_form_version" not in st.session_state:
    st.session_state.add_competency_form_version = 0

if "add_student_form_version" not in st.session_state:
    st.session_state.add_student_form_version = 0


# =========================================================
# MATERI DASAR
# =========================================================

BASE_MATERIALS = {
    "Variabel & Tipe Data": {
        "description": (
            "Variabel digunakan untuk menyimpan data. "
            "Tipe data dasar Python antara lain String, Integer, Float, dan Boolean."
        ),
        "code": 'nama = "Andi"\numur = 20\nnilai = 85.5\n\nprint(nama)\nprint(umur)\nprint(nilai)',
        "exercise": "Buat variabel nama, umur, dan nilai kemudian tampilkan semuanya.",
    },
    "Percabangan": {
        "description": (
            "Percabangan digunakan untuk mengambil keputusan berdasarkan kondisi "
            "menggunakan if dan else."
        ),
        "code": 'nilai = 80\n\nif nilai >= 75:\n    print("Lulus")\nelse:\n    print("Tidak Lulus")',
        "exercise": "Buat program yang menentukan apakah nilai mahasiswa lulus atau tidak.",
    },
    "Perulangan": {
        "description": (
            "Perulangan digunakan untuk menjalankan kode beberapa kali. "
            "Salah satu bentuk yang umum adalah for."
        ),
        "code": "for i in range(5):\n    print(i)",
        "exercise": "Buat program yang menampilkan angka 1 sampai 5 menggunakan for.",
    },
    "List": {
        "description": (
            "List digunakan untuk menyimpan beberapa data dalam satu variabel. "
            "Index List dimulai dari 0."
        ),
        "code": 'buah = ["Apel", "Mangga", "Jeruk"]\n\nprint(buah[0])',
        "exercise": "Buat List yang berisi tiga nama teman dan tampilkan nama kedua.",
    },
    "Fungsi": {
        "description": (
            "Fungsi digunakan untuk membuat blok kode yang dapat digunakan kembali "
            "dan dibuat menggunakan keyword def."
        ),
        "code": "def tambah(a, b):\n    return a + b\n\nhasil = tambah(3, 5)\nprint(hasil)",
        "exercise": "Buat fungsi untuk menghitung luas persegi.",
    },
}


# =========================================================
# DATABASE HELPERS
# =========================================================

def get_user(username, password, role):
    conn = get_connection()
    row = conn.execute(
        """
        SELECT id, username, full_name, role
        FROM users
        WHERE username = ?
          AND password = ?
          AND role = ?
          AND active = 1
        """,
        (username, password, role),
    ).fetchone()
    conn.close()
    return row


def get_competencies():
    conn = get_connection()
    rows = conn.execute(
        """
        SELECT id, name, description, active
        FROM competencies
        WHERE active = 1
        ORDER BY id
        """
    ).fetchall()
    conn.close()
    return rows


def get_competency_by_id(competency_id):
    conn = get_connection()
    row = conn.execute(
        """
        SELECT id, name, description
        FROM competencies
        WHERE id = ?
        """,
        (competency_id,),
    ).fetchone()
    conn.close()
    return row


def add_competency(name, description):
    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO competencies (name, description)
            VALUES (?, ?)
            """,
            (name.strip(), description.strip()),
        )
        conn.commit()
        return True, ""
    except sqlite3.IntegrityError:
        return False, "Kompetensi tersebut sudah ada."
    finally:
        conn.close()


def update_competency(competency_id, name, description):
    conn = get_connection()
    try:
        conn.execute(
            """
            UPDATE competencies
            SET name = ?, description = ?
            WHERE id = ?
            """,
            (name.strip(), description.strip(), competency_id),
        )
        conn.commit()
        return True, ""
    except sqlite3.IntegrityError:
        return False, "Nama kompetensi sudah digunakan."
    finally:
        conn.close()


def get_questions():
    conn = get_connection()
    rows = conn.execute(
        """
        SELECT
            q.id,
            q.competency_id,
            c.name AS competency,
            q.question,
            q.option_a,
            q.option_b,
            q.option_c,
            q.option_d,
            q.correct_answer,
            q.created_at
        FROM questions q
        JOIN competencies c
          ON c.id = q.competency_id
        ORDER BY q.id
        """
    ).fetchall()
    conn.close()
    return rows


def get_question(question_id):
    conn = get_connection()
    row = conn.execute(
        """
        SELECT *
        FROM questions
        WHERE id = ?
        """,
        (question_id,),
    ).fetchone()
    conn.close()
    return row


def add_question(
    competency_id,
    question,
    option_a,
    option_b,
    option_c,
    option_d,
    correct_answer,
):
    conn = get_connection()
    conn.execute(
        """
        INSERT INTO questions
        (
            competency_id,
            question,
            option_a,
            option_b,
            option_c,
            option_d,
            correct_answer
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            competency_id,
            question,
            option_a,
            option_b,
            option_c,
            option_d,
            correct_answer,
        ),
    )
    conn.commit()
    conn.close()


def update_question(
    question_id,
    competency_id,
    question,
    option_a,
    option_b,
    option_c,
    option_d,
    correct_answer,
):
    conn = get_connection()
    conn.execute(
        """
        UPDATE questions
        SET
            competency_id = ?,
            question = ?,
            option_a = ?,
            option_b = ?,
            option_c = ?,
            option_d = ?,
            correct_answer = ?
        WHERE id = ?
        """,
        (
            competency_id,
            question,
            option_a,
            option_b,
            option_c,
            option_d,
            correct_answer,
            question_id,
        ),
    )
    conn.commit()
    conn.close()


def delete_question(question_id):
    conn = get_connection()
    conn.execute(
        "DELETE FROM questions WHERE id = ?",
        (question_id,),
    )
    conn.commit()
    conn.close()


def delete_student(student_id):
    """Hapus akun siswa beserta hasil pre-test miliknya."""
    conn = get_connection()
    try:
        result_rows = conn.execute(
            "SELECT id FROM results WHERE student_id = ?",
            (student_id,),
        ).fetchall()

        result_ids = [row["id"] for row in result_rows]

        if result_ids:
            placeholders = ",".join("?" for _ in result_ids)
            conn.execute(
                f"DELETE FROM result_details WHERE result_id IN ({placeholders})",
                result_ids,
            )
            conn.execute(
                f"DELETE FROM results WHERE id IN ({placeholders})",
                result_ids,
            )

        conn.execute(
            "DELETE FROM users WHERE id = ? AND role = 'siswa'",
            (student_id,),
        )
        conn.commit()
        return True, ""
    except sqlite3.Error as exc:
        conn.rollback()
        return False, str(exc)
    finally:
        conn.close()


def delete_competency(competency_id):
    """Hapus kompetensi hanya jika belum dipakai soal maupun hasil siswa."""
    conn = get_connection()
    try:
        question_count = conn.execute(
            "SELECT COUNT(*) AS total FROM questions WHERE competency_id = ?",
            (competency_id,),
        ).fetchone()["total"]
        if question_count:
            return False, "Kompetensi masih digunakan oleh soal di Bank Soal."

        result_count = conn.execute(
            "SELECT COUNT(*) AS total FROM result_details WHERE competency_id = ?",
            (competency_id,),
        ).fetchone()["total"]
        if result_count:
            return False, "Kompetensi sudah tercatat pada hasil siswa dan tidak dapat dihapus."

        conn.execute("DELETE FROM competencies WHERE id = ?", (competency_id,))
        conn.commit()
        return True, ""
    except sqlite3.Error as exc:
        conn.rollback()
        return False, str(exc)
    finally:
        conn.close()


def get_students():
    conn = get_connection()
    rows = conn.execute(
        """
        SELECT id, username, full_name, active
        FROM users
        WHERE role = 'siswa'
        ORDER BY id
        """
    ).fetchall()
    conn.close()
    return rows


def add_student(username, password, full_name):
    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO users
            (username, password, role, full_name)
            VALUES (?, ?, 'siswa', ?)
            """,
            (username.strip(), password, full_name.strip()),
        )
        conn.commit()
        return True, ""
    except sqlite3.IntegrityError:
        return False, "Username tersebut sudah digunakan."
    finally:
        conn.close()


def get_student_results():
    conn = get_connection()
    rows = conn.execute(
        """
        SELECT
            r.id,
            u.id AS student_id,
            u.full_name,
            u.username,
            r.total_score,
            r.total_questions,
            r.created_at
        FROM results r
        JOIN users u
          ON u.id = r.student_id
        ORDER BY r.created_at DESC
        """
    ).fetchall()
    conn.close()
    return rows


def get_latest_result(student_id):
    conn = get_connection()
    row = conn.execute(
        """
        SELECT *
        FROM results
        WHERE student_id = ?
        ORDER BY id DESC
        LIMIT 1
        """,
        (student_id,),
    ).fetchone()
    conn.close()
    return row


def get_result_details(result_id):
    conn = get_connection()
    rows = conn.execute(
        """
        SELECT
            rd.competency_id,
            c.name AS competency,
            rd.score
        FROM result_details rd
        JOIN competencies c
          ON c.id = rd.competency_id
        WHERE rd.result_id = ?
        ORDER BY c.id
        """,
        (result_id,),
    ).fetchall()
    conn.close()
    return rows


def save_result(student_id, total_score, total_questions, competency_scores):
    conn = get_connection()
    cur = conn.cursor()

    cur.execute(
        """
        INSERT INTO results
        (student_id, total_score, total_questions)
        VALUES (?, ?, ?)
        """,
        (student_id, total_score, total_questions),
    )

    result_id = cur.lastrowid

    for competency_id, score in competency_scores.items():
        cur.execute(
            """
            INSERT INTO result_details
            (result_id, competency_id, score)
            VALUES (?, ?, ?)
            """,
            (result_id, competency_id, score),
        )

    conn.commit()
    conn.close()


# =========================================================
# NOTIFICATIONS
# =========================================================

def notify(message, icon="🎉"):
    st.session_state.pending_toast = (message, icon)


def show_pending_toast():
    pending = st.session_state.get("pending_toast")
    if pending:
        message, icon = pending
        st.toast(message, icon=icon)
        st.session_state.pending_toast = None


# =========================================================
# NAVIGATION
# =========================================================

def go_to(page):
    st.session_state.page = page
    st.rerun()


def logout():
    st.session_state.page = "landing"
    st.session_state.role = None
    st.session_state.logged_in = False
    st.session_state.user_id = None
    st.session_state.username = ""
    st.session_state.full_name = ""
    st.session_state.last_ai_answer = ""
    st.session_state.editing_question_id = None
    st.rerun()


def competency_status(score):
    if score >= 2:
        return "🟢 Dikuasai"
    if score == 1:
        return "🟡 Perlu Penguatan"
    return "🔴 Belum Dikuasai"


show_pending_toast()


# =========================================================
# STYLE
# =========================================================

st.markdown(
    """
    <style>
    .hero {
        padding: 4.5rem 2rem;
        border-radius: 28px;
        background: linear-gradient(135deg, #111827, #374151);
        color: white;
        text-align: center;
        margin-bottom: 1.5rem;
        box-shadow: 0 18px 50px rgba(17,24,39,.18);
        position: relative;
        overflow: hidden;
    }

    .hero:before,
    .hero:after {
        content: "";
        position: absolute;
        border-radius: 999px;
        background: rgba(255,255,255,.08);
    }

    .hero:before {
        width: 260px;
        height: 260px;
        right: -80px;
        top: -100px;
    }

    .hero:after {
        width: 180px;
        height: 180px;
        left: -60px;
        bottom: -80px;
    }

    .hero h1 {
        font-size: clamp(2.2rem, 5vw, 4rem);
        margin-bottom: .9rem;
        line-height: 1.05;
        position: relative;
        z-index: 1;
    }

    .hero p {
        font-size: 1.08rem;
        opacity: .95;
        line-height: 1.7;
        max-width: 760px;
        margin: 0 auto;
        position: relative;
        z-index: 1;
    }

    .lp-nav {
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 1rem;
        padding: .85rem 1rem;
        margin-bottom: 1rem;
        border: 1px solid rgba(128,128,128,.22);
        border-radius: 16px;
        backdrop-filter: blur(10px);
    }

    .lp-brand {
        font-weight: 800;
        font-size: 1rem;
        white-space: nowrap;
    }

    .lp-links {
        display: flex;
        flex-wrap: wrap;
        justify-content: flex-end;
        gap: .55rem;
    }

    .lp-links a {
        text-decoration: none;
        padding: .5rem .8rem;
        border-radius: 10px;
        color: inherit;
        font-size: .92rem;
    }

    .lp-links a:hover {
        background: rgba(128,128,128,.12);
    }

    .lp-section {
        padding: 1.7rem 0 .4rem;
        scroll-margin-top: 18px;
    }

    .lp-section h2 {
        margin-bottom: .4rem;
    }

    .lp-muted {
        opacity: .78;
        line-height: 1.7;
    }

    .lp-card-grid {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 1rem;
        margin-top: 1rem;
    }

    .lp-card {
        padding: 1.25rem;
        border: 1px solid rgba(128,128,128,.22);
        border-radius: 18px;
        min-height: 165px;
        background: rgba(128,128,128,.04);
    }

    .lp-card h3 {
        margin-top: 0;
        margin-bottom: .5rem;
    }

    .lp-step-grid {
        display: grid;
        grid-template-columns: repeat(5, minmax(0, 1fr));
        gap: .75rem;
        margin-top: 1rem;
    }

    .lp-step {
        padding: 1rem .8rem;
        border: 1px solid rgba(128,128,128,.2);
        border-radius: 16px;
        text-align: center;
        background: rgba(128,128,128,.04);
    }

    .lp-step .num {
        display: inline-flex;
        width: 30px;
        height: 30px;
        border-radius: 999px;
        align-items: center;
        justify-content: center;
        border: 1px solid rgba(128,128,128,.28);
        margin-bottom: .45rem;
        font-weight: 700;
    }

    .lp-stats {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 1rem;
        margin: 1rem 0 1.2rem;
    }

    .lp-stat {
        padding: 1.15rem;
        border-radius: 16px;
        border: 1px solid rgba(128,128,128,.2);
        text-align: center;
    }

    .lp-stat .value {
        display: block;
        font-size: 1.8rem;
        font-weight: 800;
    }

    .lp-cta {
        padding: 2rem;
        border-radius: 22px;
        border: 1px solid rgba(128,128,128,.22);
        background: linear-gradient(135deg, rgba(17,24,39,.06), rgba(55,65,81,.05));
        margin: 1.5rem 0;
    }

    .lp-footer {
        padding: 1.2rem 0 .6rem;
        margin-top: 1.2rem;
        border-top: 1px solid rgba(128,128,128,.2);
        text-align: center;
        opacity: .72;
        font-size: .9rem;
    }

    @media (max-width: 900px) {
        .lp-card-grid,
        .lp-stats {
            grid-template-columns: 1fr;
        }

        .lp-step-grid {
            grid-template-columns: 1fr 1fr;
        }

        .lp-nav {
            align-items: flex-start;
            flex-direction: column;
        }

        .lp-links {
            justify-content: flex-start;
        }
    }

    @media (max-width: 600px) {
        .hero {
            padding: 3.2rem 1.2rem;
        }

        .lp-step-grid {
            grid-template-columns: 1fr;
        }
    }

    .card {
        padding: 1.3rem;
        border: 1px solid rgba(128,128,128,.25);
        border-radius: 18px;
        margin-bottom: .8rem;
        min-height: 130px;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# =========================================================
# SIDEBARS
# =========================================================

def teacher_sidebar():
    with st.sidebar:
        st.markdown("## 👨‍🏫 Dashboard Guru")
        st.caption(st.session_state.full_name)
        st.markdown("---")

        if st.button("📊 Ringkasan", use_container_width=True):
            go_to("teacher_dashboard")

        if st.button("📝 Bank Soal", use_container_width=True):
            go_to("teacher_questions")

        if st.button("📚 Kompetensi", use_container_width=True):
            go_to("teacher_competencies")

        if st.button("👥 Akun Siswa", use_container_width=True):
            go_to("teacher_students")

        if st.button("📈 Hasil Siswa", use_container_width=True):
            go_to("teacher_results")

        st.markdown("---")

        if st.button("🚪 Keluar", use_container_width=True):
            logout()


def student_sidebar():
    with st.sidebar:
        st.markdown("## 🎓 Dashboard Siswa")
        st.caption(st.session_state.full_name)
        st.markdown("---")

        if st.button("🏠 Dashboard", use_container_width=True):
            go_to("student_dashboard")

        if st.button("📝 Pre-test", use_container_width=True):
            go_to("pretest")

        if st.button("📊 Profil Kompetensi", use_container_width=True):
            go_to("student_result")

        if st.button("📚 Materi Adaptif", use_container_width=True):
            go_to("learning")

        st.markdown("---")

        if st.button("🚪 Keluar", use_container_width=True):
            logout()


# =========================================================
# LANDING
# =========================================================

def render_landing_html(html):
    """Render landing-page HTML without Streamlit interpreting indented tags as code."""
    import textwrap
    cleaned = textwrap.dedent(html)
    cleaned = "\n".join(line.strip() for line in cleaned.splitlines())
    st.markdown(cleaned, unsafe_allow_html=True)


if st.session_state.page == "landing":

    render_landing_html("""
    <nav class="lp-nav">
      <div class="lp-brand">💻 NACIE • Adaptive Learning</div>
      <div class="lp-links">
        <a href="#tentang">Tentang</a>
        <a href="#fitur">Fitur</a>
        <a href="#cara-kerja">Cara Kerja</a>
        <a href="#penelitian">Penelitian</a>
        <a href="#login">Login</a>
      </div>
    </nav>

    <div class="hero">
      <h1>Adaptive Learning<br>Pemrograman Dasar</h1>
      <p>Sistem pembelajaran berbasis kompetensi yang memetakan kemampuan awal mahasiswa, menyediakan materi adaptif, dan memberikan dukungan Generative AI dalam satu alur belajar.</p>
    </div>
    """)

    hero_left, hero_right = st.columns([1.5, 1], gap="large")

    with hero_left:
        render_landing_html("""
        <div class="lp-section" id="tentang">
          <h2>Belajar sesuai kebutuhanmu.</h2>
          <p class="lp-muted">Mulai dari asesmen awal, lihat profil kompetensimu, lalu lanjutkan ke materi yang memang perlu diperkuat.</p>
        </div>
        """)

        cta1, cta2 = st.columns(2)
        with cta1:
            if st.button("🚀 Mulai sebagai Siswa", use_container_width=True, key="landing_start_student"):
                st.session_state.role = "siswa"
                go_to("login")

        with cta2:
            if st.button("👨‍🏫 Masuk sebagai Guru", use_container_width=True, key="landing_login_teacher"):
                st.session_state.role = "guru"
                go_to("login")

    with hero_right:
        render_landing_html("""
        <div class="lp-stats">
          <div class="lp-stat"><span class="value">5</span>Kompetensi</div>
          <div class="lp-stat"><span class="value">10</span>Soal Pre-test</div>
          <div class="lp-stat"><span class="value">AI</span>Gemini Assistant</div>
        </div>
        """)

    render_landing_html("""
    <div class="lp-section" id="fitur">
      <h2>Fitur Utama</h2>
      <p class="lp-muted">Semua komponen inti pembelajaran dirancang dalam satu sistem.</p>
      <div class="lp-card-grid">
        <div class="lp-card">
          <h3>📝 Pre-test Adaptif</h3>
          <p>Mengukur kemampuan awal mahasiswa melalui 10 soal yang mewakili lima kompetensi pemrograman dasar.</p>
        </div>
        <div class="lp-card">
          <h3>📊 Profil Kompetensi</h3>
          <p>Menampilkan status Dikuasai, Perlu Penguatan, dan Belum Dikuasai berdasarkan hasil asesmen.</p>
        </div>
        <div class="lp-card">
          <h3>📚 Materi Adaptif</h3>
          <p>Menyediakan penjelasan, contoh kode Python, dan latihan berdasarkan kompetensi yang perlu diperkuat.</p>
        </div>
        <div class="lp-card">
          <h3>🤖 Generative AI</h3>
          <p>Gemini membantu mahasiswa memahami konsep dan memperoleh petunjuk belajar tambahan secara interaktif.</p>
        </div>
        <div class="lp-card">
          <h3>👨‍🏫 Dashboard Guru</h3>
          <p>Guru dapat mengelola bank soal, kompetensi, akun siswa, serta hasil pembelajaran.</p>
        </div>
        <div class="lp-card">
          <h3>💾 Penyimpanan Data</h3>
          <p>Data pembelajaran dikelola menggunakan database SQLite yang terintegrasi dengan aplikasi.</p>
        </div>
      </div>
    </div>
    """)

    render_landing_html("""
    <div class="lp-section" id="cara-kerja">
      <h2>Cara Kerja Sistem</h2>
      <p class="lp-muted">Alur pembelajaran dirancang sederhana agar mahasiswa langsung memahami langkah yang harus dilakukan.</p>
      <div class="lp-step-grid">
        <div class="lp-step"><div class="num">1</div><strong>Login</strong><p>Masuk sebagai siswa atau guru.</p></div>
        <div class="lp-step"><div class="num">2</div><strong>Pre-test</strong><p>Ukur kompetensi awal.</p></div>
        <div class="lp-step"><div class="num">3</div><strong>Profil</strong><p>Lihat kompetensi yang perlu diperkuat.</p></div>
        <div class="lp-step"><div class="num">4</div><strong>Materi</strong><p>Pelajari materi sesuai kebutuhan.</p></div>
        <div class="lp-step"><div class="num">5</div><strong>AI Assistant</strong><p>Dapatkan bantuan belajar tambahan.</p></div>
      </div>
    </div>
    """)

    render_landing_html("""
    <div class="lp-cta" id="penelitian">
      <h2>Berbasis Penelitian</h2>
      <p class="lp-muted">Sistem ini dikembangkan sebagai platform Adaptive Learning Pemrograman Dasar berbasis profiling kompetensi dan Generative AI. Proses pembelajaran dimulai dari asesmen pengetahuan awal, dilanjutkan dengan rekomendasi materi sesuai kompetensi yang membutuhkan penguatan.</p>
    </div>
    <div id="login"></div>
    """)

    login_col1, login_col2 = st.columns(2)

    with login_col1:
        if st.button("🎓 Login Siswa / Mahasiswa", use_container_width=True, key="landing_student_login_bottom"):
            st.session_state.role = "siswa"
            go_to("login")

    with login_col2:
        if st.button("👨‍🏫 Login Guru / Pembimbing", use_container_width=True, key="landing_teacher_login_bottom"):
            st.session_state.role = "guru"
            go_to("login")

    render_landing_html("""
    <div class="lp-footer">Prototype NACIE 2026 • Adaptive Learning Pemrograman Dasar<br>Dibangun dengan Streamlit • SQLite • Gemini Generative AI</div>
    """)


# =========================================================
# LOGIN
# =========================================================

elif st.session_state.page == "login":

    if st.session_state.role == "guru":
        st.title("👨‍🏫 Login Guru / Pembimbing")
        st.info("Akun demo Guru: username = guru | password = 12345")
    else:
        st.title("🎓 Login Siswa / Mahasiswa")
        st.info(
            "Contoh akun awal: username = siswa | password = 12345. "
            "Akun siswa lain dapat dibuat oleh Guru."
        )

    with st.form("login_form"):

        username = st.text_input("Username")
        password = st.text_input("Password", type="password")

        submitted = st.form_submit_button(
            "🔐 Masuk",
            use_container_width=True,
        )

    if submitted:

        user = get_user(
            username,
            password,
            st.session_state.role,
        )

        if user:

            st.session_state.logged_in = True
            st.session_state.user_id = user["id"]
            st.session_state.username = user["username"]
            st.session_state.full_name = user["full_name"]

            if user["role"] == "guru":
                go_to("teacher_dashboard")
            else:
                go_to("student_dashboard")

        else:
            st.error(
                "Username, password, atau role tidak sesuai."
            )

    if st.button("← Kembali pilih role"):
        st.session_state.role = None
        go_to("landing")


# =========================================================
# DASHBOARD GURU
# =========================================================

elif st.session_state.page == "teacher_dashboard":

    if (
        not st.session_state.logged_in
        or st.session_state.role != "guru"
    ):
        go_to("landing")

    teacher_sidebar()

    questions = get_questions()
    competencies = get_competencies()
    students = get_students()
    results = get_student_results()

    st.title("📊 Dashboard Guru / Pembimbing")
    st.write(
        "Pusat pengelolaan pembelajaran dan pemantauan siswa."
    )

    c1, c2, c3, c4 = st.columns(4)

    c1.metric("Bank Soal", len(questions))
    c2.metric("Kompetensi", len(competencies))
    c3.metric("Akun Siswa", len(students))
    c4.metric("Hasil Pre-test", len(results))

    st.markdown("---")

    st.subheader("⚡ Akses Cepat")

    a, b, c = st.columns(3)

    with a:
        if st.button(
            "📝 Kelola Bank Soal",
            use_container_width=True,
        ):
            go_to("teacher_questions")

    with b:
        if st.button(
            "📚 Kelola Kompetensi",
            use_container_width=True,
        ):
            go_to("teacher_competencies")

    with c:
        if st.button(
            "👥 Kelola Akun Siswa",
            use_container_width=True,
        ):
            go_to("teacher_students")

    st.markdown("---")

    st.success(
        "Database SQLite aktif. Soal, kompetensi, akun siswa, "
        "dan hasil pre-test disimpan secara permanen di folder project."
    )


# =========================================================
# BANK SOAL GURU
# =========================================================

elif st.session_state.page == "teacher_questions":

    if (
        not st.session_state.logged_in
        or st.session_state.role != "guru"
    ):
        go_to("landing")

    teacher_sidebar()

    st.title("📝 Bank Soal")

    st.write(
        "Guru dapat menambahkan, mengedit, dan menghapus soal. "
        "Semua perubahan disimpan ke SQLite."
    )

    competencies = get_competencies()
    questions = get_questions()

    if not competencies:
        st.warning(
            "Belum ada kompetensi. Tambahkan kompetensi terlebih dahulu."
        )

    else:

        st.metric("Total Soal", len(questions))

        st.markdown("---")

        # -------------------------------------------------
        # EDIT SOAL
        # -------------------------------------------------

        if st.session_state.editing_question_id is not None:

            question_id = st.session_state.editing_question_id
            q = get_question(question_id)

            if q is None:

                st.session_state.editing_question_id = None
                st.rerun()

            st.subheader(
                f"✏️ Edit Soal #{question_id}"
            )

            competency_names = [
                row["name"] for row in competencies
            ]

            current_competency = get_competency_by_id(
                q["competency_id"]
            )

            current_name = (
                current_competency["name"]
                if current_competency
                else competency_names[0]
            )

            current_index = (
                competency_names.index(current_name)
                if current_name in competency_names
                else 0
            )

            current_answer = q["correct_answer"]

            with st.form(
                f"edit_question_{question_id}"
            ):

                edit_competency = st.selectbox(
                    "Kompetensi",
                    competency_names,
                    index=current_index,
                )

                edit_question = st.text_area(
                    "Pertanyaan",
                    value=q["question"],
                )

                edit_a = st.text_input(
                    "Pilihan A",
                    value=q["option_a"],
                )

                edit_b = st.text_input(
                    "Pilihan B",
                    value=q["option_b"],
                )

                edit_c = st.text_input(
                    "Pilihan C",
                    value=q["option_c"],
                )

                edit_d = st.text_input(
                    "Pilihan D",
                    value=q["option_d"],
                )

                answer_options = [
                    edit_a,
                    edit_b,
                    edit_c,
                    edit_d,
                ]

                answer_index = (
                    answer_options.index(current_answer)
                    if current_answer in answer_options
                    else 0
                )

                edit_answer = st.selectbox(
                    "Jawaban benar",
                    answer_options,
                    index=answer_index,
                )

                save_edit = st.form_submit_button(
                    "💾 Simpan Perubahan",
                    use_container_width=True,
                )

            if save_edit:

                if (
                    not edit_question.strip()
                    or any(
                        not x.strip()
                        for x in answer_options
                    )
                ):

                    st.warning(
                        "Pertanyaan dan semua pilihan harus diisi."
                    )

                else:

                    selected_competency_id = next(
                        row["id"]
                        for row in competencies
                        if row["name"] == edit_competency
                    )

                    update_question(
                        question_id,
                        selected_competency_id,
                        edit_question,
                        edit_a,
                        edit_b,
                        edit_c,
                        edit_d,
                        edit_answer,
                    )

                    st.session_state.editing_question_id = None

                    notify("✅ Soal berhasil diperbarui!", "🎉")
                    st.rerun()

            if st.button(
                "Batal Edit",
                use_container_width=True,
            ):

                st.session_state.editing_question_id = None
                st.rerun()

            st.markdown("---")

        # -------------------------------------------------
        # DAFTAR SOAL
        # -------------------------------------------------

        for display_number, q in enumerate(questions, start=1):

            with st.expander(
                f"Soal {display_number} • {q['competency']}"
            ):

                st.write(q["question"])

                st.write(f"A. {q['option_a']}")
                st.write(f"B. {q['option_b']}")
                st.write(f"C. {q['option_c']}")
                st.write(f"D. {q['option_d']}")

                st.success(
                    f"Jawaban benar: {q['correct_answer']}"
                )

                edit_col, delete_col = st.columns(2)

                with edit_col:

                    if st.button(
                        "✏️ Edit Soal",
                        key=f"edit_{q['id']}",
                        use_container_width=True,
                    ):

                        st.session_state.editing_question_id = q["id"]
                        st.rerun()

                with delete_col:

                    if st.button(
                        "🗑️ Hapus Soal",
                        key=f"delete_{q['id']}",
                        use_container_width=True,
                    ):

                        delete_question(q["id"])

                        notify("🗑️ Soal berhasil dihapus!", "✅")
                        st.rerun()

        # -------------------------------------------------
        # TAMBAH SOAL
        # -------------------------------------------------

        st.markdown("---")

        st.subheader("➕ Tambahkan Soal Baru")

        competency_names = [
            row["name"] for row in competencies
        ]

        with st.form(f"add_question_form_{st.session_state.add_question_form_version}"):

            selected_competency = st.selectbox(
                "Kompetensi",
                competency_names,
                key=f"add_question_competency_{st.session_state.add_question_form_version}",
            )

            question_text = st.text_area(
                "Pertanyaan",
                placeholder="Tuliskan pertanyaan...",
                key=f"add_question_text_{st.session_state.add_question_form_version}",
            )

            option_a = st.text_input("Pilihan A", key=f"add_question_option_a_{st.session_state.add_question_form_version}")
            option_b = st.text_input("Pilihan B", key=f"add_question_option_b_{st.session_state.add_question_form_version}")
            option_c = st.text_input("Pilihan C", key=f"add_question_option_c_{st.session_state.add_question_form_version}")
            option_d = st.text_input("Pilihan D", key=f"add_question_option_d_{st.session_state.add_question_form_version}")

            correct_answer = st.selectbox(
                "Jawaban benar",
                [
                    "Pilihan A",
                    "Pilihan B",
                    "Pilihan C",
                    "Pilihan D",
                ],
                index=None,
                placeholder="Pilih jawaban benar...",
                key=f"add_question_correct_answer_{st.session_state.add_question_form_version}",
            )

            add_button = st.form_submit_button(
                "💾 Simpan Soal",
                use_container_width=True,
            )

        if add_button:

            options = [
                option_a,
                option_b,
                option_c,
                option_d,
            ]

            if not question_text.strip():

                st.warning(
                    "Pertanyaan harus diisi."
                )

            elif any(
                not option.strip()
                for option in options
            ):

                st.warning(
                    "Semua pilihan jawaban harus diisi."
                )

            else:

                competency_id = next(
                    row["id"]
                    for row in competencies
                    if row["name"] == selected_competency
                )

                if correct_answer is None:
                    st.warning("Silakan pilih jawaban yang benar.")
                    st.stop()

                correct_index = [
                    "Pilihan A",
                    "Pilihan B",
                    "Pilihan C",
                    "Pilihan D",
                ].index(correct_answer)

                add_question(
                    competency_id,
                    question_text,
                    option_a,
                    option_b,
                    option_c,
                    option_d,
                    options[correct_index],
                )

                st.session_state.add_question_form_version += 1
                notify("✅ Soal baru berhasil disimpan!", "🎉")
                st.rerun()


# =========================================================
# KELOLA KOMPETENSI
# =========================================================

elif st.session_state.page == "teacher_competencies":

    if (
        not st.session_state.logged_in
        or st.session_state.role != "guru"
    ):
        go_to("landing")

    teacher_sidebar()

    st.title("📚 Kelola Kompetensi")

    st.write(
        "Guru dapat menambahkan kompetensi baru sesuai materi "
        "Pemrograman Dasar. Kompetensi ini dapat langsung digunakan "
        "ketika membuat soal."
    )

    competencies = get_competencies()

    st.subheader("Kompetensi Saat Ini")

    for competency in competencies:

        with st.expander(
            f"📘 {competency['name']}"
        ):

            st.write(
                competency["description"]
                or "Belum ada deskripsi."
            )

            st.caption(
                f"ID kompetensi: {competency['id']}"
            )

            if st.button(
                "🗑️ Hapus Kompetensi",
                key=f"delete_competency_{competency['id']}",
                use_container_width=True,
            ):
                st.session_state.confirm_delete_competency_id = competency["id"]
                st.rerun()

            if st.session_state.confirm_delete_competency_id == competency["id"]:
                st.warning(
                    f"⚠️ Yakin ingin menghapus kompetensi **{competency['name']}**?"
                )
                confirm_col, cancel_col = st.columns(2)
                with confirm_col:
                    if st.button(
                        "✅ Ya, Hapus",
                        key=f"confirm_delete_competency_{competency['id']}",
                        use_container_width=True,
                    ):
                        success, message = delete_competency(competency["id"])
                        st.session_state.confirm_delete_competency_id = None
                        if success:
                            notify(f"🗑️ Kompetensi '{competency['name']}' berhasil dihapus!", "✅")
                            st.rerun()
                        else:
                            st.error(message)
                with cancel_col:
                    if st.button(
                        "Batal",
                        key=f"cancel_delete_competency_{competency['id']}",
                        use_container_width=True,
                    ):
                        st.session_state.confirm_delete_competency_id = None
                        st.rerun()

    st.markdown("---")

    st.subheader("➕ Tambahkan Kompetensi Baru")

    with st.form(f"add_competency_form_{st.session_state.add_competency_form_version}"):

        name = st.text_input(
            "Nama kompetensi",
            placeholder="Contoh: Dictionary",
            key=f"add_competency_name_{st.session_state.add_competency_form_version}",
        )

        description = st.text_area(
            "Deskripsi kompetensi",
            placeholder="Jelaskan kompetensi secara singkat...",
            key=f"add_competency_description_{st.session_state.add_competency_form_version}",
        )

        submit = st.form_submit_button(
            "💾 Simpan Kompetensi",
            use_container_width=True,
        )

    if submit:

        if not name.strip():

            st.warning(
                "Nama kompetensi harus diisi."
            )

        else:

            success, message = add_competency(
                name,
                description,
            )

            if success:

                st.session_state.add_competency_form_version += 1
                notify(f"✅ Kompetensi '{name}' berhasil ditambahkan!", "🎉")
                st.rerun()

            else:

                st.error(message)


# =========================================================
# AKUN SISWA
# =========================================================

elif st.session_state.page == "teacher_students":

    if (
        not st.session_state.logged_in
        or st.session_state.role != "guru"
    ):
        go_to("landing")

    teacher_sidebar()

    st.title("👥 Akun Siswa")

    st.write(
        "Satu Guru dapat membuat banyak akun Siswa. "
        "Setiap siswa memiliki username dan password sendiri."
    )

    students = get_students()

    st.metric(
        "Jumlah Akun Siswa",
        len(students),
    )

    st.markdown("---")

    st.subheader("➕ Buat Akun Siswa")

    with st.form(f"add_student_form_{st.session_state.add_student_form_version}"):

        full_name = st.text_input(
            "Nama lengkap siswa",
            placeholder="Contoh: Andi Pratama",
            key=f"add_student_full_name_{st.session_state.add_student_form_version}",
        )

        username = st.text_input(
            "Username siswa",
            placeholder="Contoh: andi",
            key=f"add_student_username_{st.session_state.add_student_form_version}",
        )

        password = st.text_input(
            "Password siswa",
            type="password",
            placeholder="Masukkan password",
            key=f"add_student_password_{st.session_state.add_student_form_version}",
        )

        create_student = st.form_submit_button(
            "👤 Buat Akun Siswa",
            use_container_width=True,
        )

    if create_student:

        if (
            not full_name.strip()
            or not username.strip()
            or not password
        ):

            st.warning(
                "Nama, username, dan password harus diisi."
            )

        else:

            success, message = add_student(
                username,
                password,
                full_name,
            )

            if success:

                st.session_state.add_student_form_version += 1
                notify(f"✅ Akun siswa '{full_name}' berhasil dibuat!", "🎉")
                st.rerun()

            else:

                st.error(message)

    st.markdown("---")

    st.subheader("📋 Daftar Akun Siswa")

    students = get_students()

    if not students:

        st.info(
            "Belum ada akun siswa."
        )

    else:

        for student in students:

            student_col, delete_col = st.columns([5, 1])

            with student_col:
                st.write(
                    f"🎓 **{student['full_name']}** "
                    f"— username: `{student['username']}`"
                )

            with delete_col:
                if st.button(
                    "🗑️ Hapus",
                    key=f"delete_student_{student['id']}",
                    use_container_width=True,
                ):
                    st.session_state.confirm_delete_student_id = student["id"]
                    st.rerun()

            if st.session_state.confirm_delete_student_id == student["id"]:
                st.warning(
                    f"⚠️ Yakin ingin menghapus akun siswa **{student['full_name']}** "
                    f"(`{student['username']}`)? Hasil pre-test siswa ini juga akan dihapus."
                )
                confirm_col, cancel_col = st.columns(2)

                with confirm_col:
                    if st.button(
                        "✅ Ya, Hapus",
                        key=f"confirm_delete_student_{student['id']}",
                        use_container_width=True,
                    ):
                        success, message = delete_student(student["id"])
                        st.session_state.confirm_delete_student_id = None

                        if success:
                            notify(f"🗑️ Akun siswa '{student['full_name']}' berhasil dihapus!", "✅")
                            st.rerun()
                        else:
                            st.error(f"Gagal menghapus akun siswa: {message}")

                with cancel_col:
                    if st.button(
                        "Batal",
                        key=f"cancel_delete_student_{student['id']}",
                        use_container_width=True,
                    ):
                        st.session_state.confirm_delete_student_id = None
                        st.rerun()


# =========================================================
# HASIL SISWA
# =========================================================

elif st.session_state.page == "teacher_results":

    if (
        not st.session_state.logged_in
        or st.session_state.role != "guru"
    ):
        go_to("landing")

    teacher_sidebar()

    st.title("📈 Hasil Siswa")

    results = get_student_results()

    if not results:

        st.info(
            "Belum ada siswa yang menyelesaikan pre-test."
        )

    else:

        for result in results:

            with st.expander(
                f"{result['full_name']} • "
                f"{result['total_score']}/"
                f"{result['total_questions']} • "
                f"{result['created_at']}"
            ):

                st.write(
                    f"**Username:** {result['username']}"
                )

                st.write(
                    f"**Skor:** "
                    f"{result['total_score']}/"
                    f"{result['total_questions']}"
                )

                details = get_result_details(
                    result["id"]
                )

                for detail in details:

                    st.write(
                        f"**{detail['competency']}**: "
                        f"{detail['score']}/2 → "
                        f"{competency_status(detail['score'])}"
                    )


# =========================================================
# DASHBOARD SISWA
# =========================================================

elif st.session_state.page == "student_dashboard":

    if (
        not st.session_state.logged_in
        or st.session_state.role != "siswa"
    ):
        go_to("landing")

    student_sidebar()

    st.markdown(
        """
        <div class="hero">
            <h1>🎓 Dashboard Siswa</h1>
            <p>
                Selamat datang. Mulai dengan pre-test untuk
                mengetahui kompetensi awal Anda.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    latest = get_latest_result(
        st.session_state.user_id
    )

    st.subheader("🚀 Menu Pembelajaran")

    c1, c2, c3 = st.columns(3)

    with c1:

        st.markdown("### 📝 Pre-test")
        st.write("Ukur kompetensi awal.")

        if st.button(
            "Mulai Pre-test",
            use_container_width=True,
        ):
            go_to("pretest")

    with c2:

        st.markdown("### 📊 Profil")

        if latest:

            st.write(
                f"Skor terakhir: "
                f"{latest['total_score']}/"
                f"{latest['total_questions']}"
            )

        else:

            st.write(
                "Belum ada hasil."
            )

        if st.button(
            "Lihat Profil",
            use_container_width=True,
        ):
            go_to("student_result")

    with c3:

        st.markdown("### 📚 Materi")
        st.write("Belajar sesuai kebutuhan.")

        if st.button(
            "Buka Materi",
            use_container_width=True,
        ):
            go_to("learning")


# =========================================================
# PRE-TEST SISWA
# =========================================================

elif st.session_state.page == "pretest":

    if (
        not st.session_state.logged_in
        or st.session_state.role != "siswa"
    ):
        go_to("landing")

    student_sidebar()

    st.title("📝 Pre-test Pemrograman Dasar")

    st.write(
        "Jawablah semua soal. Hasil akan disimpan ke database."
    )

    questions = get_questions()

    if not questions:

        st.error(
            "Belum ada soal."
        )

    else:

        with st.form("pretest_form"):

            answers = []

            for q in questions:

                st.subheader(
                    f"Soal {q['id']}"
                )

                st.caption(
                    f"Kompetensi: {q['competency']}"
                )

                st.write(
                    q["question"]
                )

                answer = st.radio(
                    "Pilih jawaban:",
                    [
                        q["option_a"],
                        q["option_b"],
                        q["option_c"],
                        q["option_d"],
                    ],
                    key=f"answer_{q['id']}",
                    index=None,
                )

                answers.append(
                    (q, answer)
                )

                st.markdown("---")

            submitted = st.form_submit_button(
                "📊 Selesai & Simpan Hasil",
                use_container_width=True,
            )

        if submitted:

            unanswered = [
                q
                for q, answer in answers
                if answer is None
            ]

            if unanswered:

                st.warning(
                    f"Masih ada {len(unanswered)} soal "
                    "yang belum dijawab."
                )

            else:

                competency_scores = {
                    competency["id"]: 0
                    for competency in get_competencies()
                }

                total_score = 0

                for q, answer in answers:

                    if answer == q["correct_answer"]:

                        total_score += 1

                        if q["competency_id"] in competency_scores:
                            competency_scores[
                                q["competency_id"]
                            ] += 1

                save_result(
                    st.session_state.user_id,
                    total_score,
                    len(questions),
                    competency_scores,
                )

                notify("✅ Hasil pre-test berhasil disimpan!", "🎉")
                go_to(
                    "student_result"
                )


# =========================================================
# PROFIL KOMPETENSI SISWA
# =========================================================

elif st.session_state.page == "student_result":

    if (
        not st.session_state.logged_in
        or st.session_state.role != "siswa"
    ):
        go_to("landing")

    student_sidebar()

    st.title("📊 Profil Kompetensi")

    result = get_latest_result(
        st.session_state.user_id
    )

    if not result:

        st.info(
            "Anda belum mengerjakan pre-test."
        )

        if st.button(
            "📝 Kerjakan Pre-test",
            use_container_width=True,
        ):
            go_to("pretest")

    else:

        st.metric(
            "Skor Keseluruhan",
            f"{result['total_score']}/"
            f"{result['total_questions']}",
        )

        st.caption(
            f"Hasil terakhir: {result['created_at']}"
        )

        st.markdown("---")

        details = get_result_details(
            result["id"]
        )

        weak = []

        for detail in details:

            score = detail["score"]

            st.write(
                f"**{detail['competency']}: "
                f"{score}/2 → "
                f"{competency_status(score)}**"
            )

            if score < 2:
                weak.append(
                    detail["competency"]
                )

        st.markdown("---")

        st.subheader(
            "🎯 Rekomendasi Pembelajaran"
        )

        if weak:

            st.write(
                "Kompetensi yang perlu diperkuat:"
            )

            for topic in weak:
                st.write(
                    f"👉 **{topic}**"
                )

        else:

            st.success(
                "🎉 Semua kompetensi yang dinilai telah dikuasai."
            )

        st.markdown("---")

        if st.button(
            "📚 Lanjut ke Materi Adaptif",
            use_container_width=True,
        ):
            go_to("learning")


# =========================================================
# MATERI ADAPTIF + GEMINI
# =========================================================

elif st.session_state.page == "learning":

    if (
        not st.session_state.logged_in
        or st.session_state.role != "siswa"
    ):
        go_to("landing")

    student_sidebar()

    st.title(
        "🎯 Materi Pembelajaran Adaptif"
    )

    competencies = get_competencies()

    result = get_latest_result(
        st.session_state.user_id
    )

    recommended_topics = []

    if result:

        details = get_result_details(
            result["id"]
        )

        recommended_topics = [
            detail["competency"]
            for detail in details
            if detail["score"] < 2
        ]

    available_topics = [
        row["name"]
        for row in competencies
    ]

    if recommended_topics:

        st.info(
            "Materi berikut direkomendasikan berdasarkan "
            "hasil pre-test Anda."
        )

        topics = [
            topic
            for topic in recommended_topics
            if topic in available_topics
        ]

        if not topics:
            topics = available_topics

    else:

        topics = available_topics

    if not topics:

        st.warning(
            "Belum ada kompetensi."
        )

    else:

        selected_topic = st.selectbox(
            "Pilih materi:",
            topics,
        )

        selected_competency = next(
            (
                row
                for row in competencies
                if row["name"] == selected_topic
            ),
            None,
        )

        st.markdown("---")

        st.subheader(
            f"📚 {selected_topic}"
        )

        if selected_competency:
            st.write(
                selected_competency["description"]
                or "Materi kompetensi ini sedang dikembangkan."
            )

        if selected_topic in BASE_MATERIALS:

            material = BASE_MATERIALS[
                selected_topic
            ]

            st.write(
                "**Contoh kode:**"
            )

            st.code(
                material["code"],
                language="python",
            )

            st.write(
                "**Latihan:**"
            )

            st.info(
                material["exercise"]
            )

        else:

            st.info(
                "Kompetensi baru sudah tersedia di sistem. "
                "Materi khusus untuk kompetensi ini dapat dikembangkan "
                "pada tahap berikutnya."
            )

        st.markdown("---")

        st.subheader(
            "🤖 Asisten Belajar AI"
        )

        question = st.text_area(
            "Pertanyaan Anda:",
            placeholder=(
                "Contoh: Saya belum memahami konsep ini. "
                "Bisa dijelaskan dengan sederhana?"
            ),
        )

        if st.button(
            "🤖 Tanya Gemini",
            use_container_width=True,
        ):

            if not question.strip():

                st.warning(
                    "Silakan tuliskan pertanyaan terlebih dahulu."
                )

            elif client is None:

                st.error(
                    "Gemini belum terhubung. "
                    "Pastikan GEMINI_API_KEY sudah tersedia."
                )

            else:

                material_text = (
                    BASE_MATERIALS[selected_topic]["description"]
                    if selected_topic in BASE_MATERIALS
                    else (
                        selected_competency["description"]
                        if selected_competency
                        else ""
                    )
                )

                prompt = f"""
Kamu adalah tutor Pemrograman Dasar untuk mahasiswa Pendidikan Informatika tingkat pemula.

Kompetensi:
{selected_topic}

Materi:
{material_text}

Pertanyaan mahasiswa:
{question}

Jawab dalam bahasa Indonesia yang sederhana dan profesional.

Aturan:
1. Jelaskan konsep dengan jelas.
2. Berikan petunjuk bertahap.
3. Jangan langsung memberikan jawaban akhir untuk latihan.
4. Gunakan contoh Python sederhana jika diperlukan.
5. Dorong mahasiswa untuk mencoba sendiri.
"""

                with st.spinner(
                    "Gemini sedang menyiapkan bantuan..."
                ):

                    try:

                        response = client.models.generate_content(
                            model=GEMINI_MODEL,
                            contents=prompt,
                        )

                        st.session_state.last_ai_answer = (
                            response.text
                        )

                    except Exception as error:

                        st.error(
                            "Terjadi masalah saat menghubungkan ke Gemini."
                        )

                        st.caption(
                            str(error)
                        )

        if st.session_state.last_ai_answer:

            st.markdown("---")

            st.markdown(
                "### 💡 Bantuan Gemini"
            )

            st.write(
                st.session_state.last_ai_answer
            )


# =========================================================
# FOOTER
# =========================================================

st.markdown("---")

st.caption(
    "Prototype NACIE 2026 • Adaptive Learning Pemrograman Dasar"
)
