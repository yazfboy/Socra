-- ============================================================================
-- Socra Backend Core - SQLite Schema (Goi 4)
-- 5 core tables: users, problems, sessions, turns, evaluations
-- ============================================================================

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY,
    student_code_hash TEXT NOT NULL,
    display_name_redacted TEXT NOT NULL DEFAULT '[STUDENT]',
    full_name TEXT NOT NULL DEFAULT '',
    class_name TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS problems (
    problem_id TEXT PRIMARY KEY,
    subject TEXT NOT NULL CHECK (subject IN ('calculus', 'algebra')),
    topic TEXT NOT NULL,
    subtopic TEXT DEFAULT '',
    difficulty TEXT DEFAULT 'medium',
    prompt_latex TEXT NOT NULL,
    expected_answer_latex TEXT NOT NULL,
    expected_answer_sympy TEXT DEFAULT '',
    check_type TEXT NOT NULL,
    solution_steps_json TEXT NOT NULL DEFAULT '[]',
    rubric_json TEXT NOT NULL DEFAULT '{}',
    variant_templates_json TEXT NOT NULL DEFAULT '[]',
    is_mandatory INTEGER NOT NULL DEFAULT 0,
    pinned_tier2_template_id TEXT,
    pinned_tier3_template_id TEXT,
    custom_tier1_question TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    problem_id TEXT NOT NULL,
    subject TEXT NOT NULL CHECK (subject IN ('calculus', 'algebra')),
    status TEXT NOT NULL CHECK (status IN ('in_progress', 'completed', 'aborted')) DEFAULT 'in_progress',
    current_tier INTEGER NOT NULL CHECK (current_tier IN (1, 2, 3)) DEFAULT 1,
    submission_mode TEXT NOT NULL CHECK (submission_mode IN ('text', 'ocr', 'hybrid')) DEFAULT 'text',
    ocr_image_path TEXT,
    ocr_result_json TEXT,
    submitted_answer_latex TEXT DEFAULT '',
    submitted_reasoning TEXT DEFAULT '',
    initial_sympy_status TEXT DEFAULT 'skipped',
    active_variant_json TEXT,
    tier3_triggered INTEGER NOT NULL DEFAULT 0,
    tier3_reason TEXT,
    ready_to_finish INTEGER NOT NULL DEFAULT 0,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    total_duration_ms REAL NOT NULL DEFAULT 0.0,
    total_llm_latency_ms REAL NOT NULL DEFAULT 0.0,
    FOREIGN KEY (user_id) REFERENCES users(user_id),
    FOREIGN KEY (problem_id) REFERENCES problems(problem_id)
);

CREATE TABLE IF NOT EXISTS turns (
    turn_id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    turn_no INTEGER NOT NULL,
    tier INTEGER NOT NULL CHECK (tier IN (1, 2, 3)),
    role TEXT NOT NULL CHECK (role IN ('system', 'student')) DEFAULT 'student',
    prompt_text TEXT NOT NULL DEFAULT '',
    variant_id TEXT,
    variant_params_json TEXT DEFAULT '{}',
    expected_answer_latex TEXT,
    check_type TEXT,
    student_raw_hash TEXT DEFAULT '',
    student_sanitized_input TEXT DEFAULT '',
    student_answer_latex TEXT DEFAULT '',
    student_reasoning TEXT DEFAULT '',
    injection_flagged INTEGER NOT NULL DEFAULT 0,
    injection_flags_json TEXT NOT NULL DEFAULT '[]',
    pii_redacted INTEGER NOT NULL DEFAULT 0,
    sympy_status TEXT NOT NULL DEFAULT 'skipped',
    sympy_detail TEXT DEFAULT '',
    sympy_time_ms REAL NOT NULL DEFAULT 0.0,
    rubric_score INTEGER,
    reasoning_valid INTEGER,
    contradiction_detected INTEGER NOT NULL DEFAULT 0,
    llm_feedback TEXT DEFAULT '',
    llm_latency_ms REAL NOT NULL DEFAULT 0.0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS evaluations (
    eval_id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL UNIQUE,
    user_id TEXT NOT NULL,
    problem_id TEXT NOT NULL,
    subject TEXT NOT NULL CHECK (subject IN ('calculus', 'algebra')),
    tier1_score REAL NOT NULL DEFAULT 0.0,
    tier2_score REAL NOT NULL DEFAULT 0.0,
    tier3_score REAL,
    final_score REAL NOT NULL DEFAULT 0.0,
    understanding_level TEXT NOT NULL CHECK (understanding_level IN ('Hieu', 'ChuaChac', 'ChuaHieu')),
    tier3_triggered INTEGER NOT NULL DEFAULT 0,
    contradiction_flags_json TEXT NOT NULL DEFAULT '[]',
    injection_count INTEGER NOT NULL DEFAULT 0,
    sympy_parse_error_count INTEGER NOT NULL DEFAULT 0,
    ocr_error_flags_json TEXT NOT NULL DEFAULT '[]',
    total_duration_ms REAL NOT NULL DEFAULT 0.0,
    total_llm_latency_ms REAL NOT NULL DEFAULT 0.0,
    summary_feedback TEXT NOT NULL DEFAULT '',
    teacher_level TEXT CHECK (teacher_level IS NULL OR teacher_level IN ('Hieu', 'ChuaChac', 'ChuaHieu')),
    teacher_score_10 REAL,
    teacher_note TEXT NOT NULL DEFAULT '',
    teacher_decided_at TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE,
    FOREIGN KEY (user_id) REFERENCES users(user_id),
    FOREIGN KEY (problem_id) REFERENCES problems(problem_id)
);

CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_problem ON sessions(problem_id);
CREATE INDEX IF NOT EXISTS idx_turns_session ON turns(session_id, turn_no);
CREATE INDEX IF NOT EXISTS idx_evaluations_subject_level ON evaluations(subject, understanding_level);
