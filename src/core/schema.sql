-- ============================================================================
-- Socra Backend Core - SQLite Schema (Goi 4 + Phase 7 LMS Platform)
-- Core tables (Goi 4): users, problems, sessions, turns, evaluations
-- Phase 7.1 LMS Auth & Classes: auth_sessions, classes, class_enrollments
-- Phase 7.2A Exams: objective_questions, exams, exam_items, exam_attempts, exam_item_responses
-- Phase 7.2B Learning Loop: fsrs_cards, study_goals, comprehensive_tests
-- ============================================================================

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY,
    student_code_hash TEXT NOT NULL,
    display_name_redacted TEXT NOT NULL DEFAULT '[STUDENT]',
    full_name TEXT NOT NULL DEFAULT '',
    class_name TEXT NOT NULL DEFAULT '',
    username TEXT,
    role TEXT NOT NULL DEFAULT 'student' CHECK (role IN ('student', 'teacher')),
    password_hash TEXT NOT NULL DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1,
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
    scope TEXT NOT NULL DEFAULT 'shared' CHECK (scope IN ('shared', 'class')),
    class_id TEXT,
    created_by TEXT,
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
    class_id TEXT,
    exam_attempt_id TEXT,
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

-- ----------------------------------------------------------------------------
-- Phase 7.1: LMS Authentication & Course Classes
-- ----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS auth_sessions (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('student', 'teacher')),
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    revoked INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS classes (
    class_id TEXT PRIMARY KEY,
    class_code TEXT NOT NULL UNIQUE,
    class_name TEXT NOT NULL,
    subject TEXT NOT NULL CHECK (subject IN ('calculus', 'algebra')),
    teacher_id TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (teacher_id) REFERENCES users(user_id)
);

CREATE TABLE IF NOT EXISTS class_enrollments (
    enrollment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    class_id TEXT NOT NULL,
    student_id TEXT NOT NULL,
    enrolled_at TEXT NOT NULL,
    UNIQUE(class_id, student_id),
    FOREIGN KEY (class_id) REFERENCES classes(class_id) ON DELETE CASCADE,
    FOREIGN KEY (student_id) REFERENCES users(user_id) ON DELETE CASCADE
);

-- ----------------------------------------------------------------------------
-- Phase 7.2A: Objective Questions & Hybrid Exams (MCQ/T-F + Essay + Oral)
-- ----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS objective_questions (
    question_id TEXT PRIMARY KEY,
    subject TEXT NOT NULL CHECK (subject IN ('calculus', 'algebra')),
    topic TEXT NOT NULL,
    subtopic TEXT NOT NULL DEFAULT '',
    difficulty TEXT NOT NULL DEFAULT 'medium',
    question_type TEXT NOT NULL CHECK (question_type IN ('mcq', 'true_false')),
    prompt_latex TEXT NOT NULL,
    options_json TEXT NOT NULL DEFAULT '[]',
    correct_option TEXT NOT NULL,
    explanation TEXT NOT NULL DEFAULT '',
    scope TEXT NOT NULL DEFAULT 'shared' CHECK (scope IN ('shared', 'class')),
    class_id TEXT,
    created_by TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS exams (
    exam_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    subject TEXT NOT NULL CHECK (subject IN ('calculus', 'algebra')),
    scope TEXT NOT NULL DEFAULT 'shared' CHECK (scope IN ('shared', 'class')),
    class_id TEXT,
    created_by TEXT,
    config_json TEXT NOT NULL DEFAULT '{}',
    is_published INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS exam_items (
    item_id INTEGER PRIMARY KEY AUTOINCREMENT,
    exam_id TEXT NOT NULL,
    item_order INTEGER NOT NULL,
    item_type TEXT NOT NULL CHECK (item_type IN ('mcq', 'true_false', 'essay')),
    question_ref_id TEXT NOT NULL,
    points REAL NOT NULL DEFAULT 1.0,
    is_mandatory_oral INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (exam_id) REFERENCES exams(exam_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS exam_attempts (
    attempt_id TEXT PRIMARY KEY,
    exam_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    class_id TEXT,
    subject TEXT NOT NULL CHECK (subject IN ('calculus', 'algebra')),
    status TEXT NOT NULL CHECK (status IN ('in_progress', 'objective_submitted', 'oral_in_progress', 'completed')) DEFAULT 'in_progress',
    answers_json TEXT NOT NULL DEFAULT '{}',
    objective_score REAL NOT NULL DEFAULT 0.0,
    objective_max REAL NOT NULL DEFAULT 0.0,
    oral_selection_json TEXT NOT NULL DEFAULT '[]',
    oral_session_ids_json TEXT NOT NULL DEFAULT '[]',
    total_score REAL,
    started_at TEXT NOT NULL,
    submitted_at TEXT,
    completed_at TEXT,
    FOREIGN KEY (exam_id) REFERENCES exams(exam_id),
    FOREIGN KEY (user_id) REFERENCES users(user_id)
);

CREATE TABLE IF NOT EXISTS exam_item_responses (
    response_id INTEGER PRIMARY KEY AUTOINCREMENT,
    attempt_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    subject TEXT NOT NULL CHECK (subject IN ('calculus', 'algebra')),
    topic TEXT NOT NULL,
    subtopic TEXT NOT NULL DEFAULT '',
    item_type TEXT NOT NULL CHECK (item_type IN ('mcq', 'true_false', 'essay')),
    question_ref_id TEXT NOT NULL,
    student_answer TEXT NOT NULL DEFAULT '',
    is_correct INTEGER,
    score_ratio REAL,
    sympy_status TEXT NOT NULL DEFAULT 'skipped',
    oral_session_id TEXT,
    is_valid_evidence INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    FOREIGN KEY (attempt_id) REFERENCES exam_attempts(attempt_id) ON DELETE CASCADE,
    FOREIGN KEY (user_id) REFERENCES users(user_id)
);

-- ----------------------------------------------------------------------------
-- Phase 7.2B: Mastery, FSRS-4.5 Spaced Repetition & Comprehensive Tests
-- ----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS fsrs_cards (
    card_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    subject TEXT NOT NULL CHECK (subject IN ('calculus', 'algebra')),
    topic TEXT NOT NULL,
    stability REAL NOT NULL DEFAULT 1.0,
    difficulty REAL NOT NULL DEFAULT 5.0,
    elapsed_days REAL NOT NULL DEFAULT 0.0,
    scheduled_days REAL NOT NULL DEFAULT 1.0,
    reps INTEGER NOT NULL DEFAULT 0,
    lapses INTEGER NOT NULL DEFAULT 0,
    state TEXT NOT NULL DEFAULT 'new' CHECK (state IN ('new', 'learning', 'review', 'relearning')),
    last_rating INTEGER,
    due_at TEXT NOT NULL,
    last_reviewed_at TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(user_id, subject, topic),
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS study_goals (
    goal_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    subject TEXT NOT NULL CHECK (subject IN ('calculus', 'algebra')),
    target_exam_date TEXT NOT NULL,
    daily_limit INTEGER NOT NULL DEFAULT 10,
    updated_at TEXT NOT NULL,
    UNIQUE(user_id, subject),
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS comprehensive_tests (
    test_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    subject TEXT NOT NULL CHECK (subject IN ('calculus', 'algebra')),
    status TEXT NOT NULL DEFAULT 'in_progress' CHECK (status IN ('in_progress', 'completed')),
    questions_json TEXT NOT NULL DEFAULT '[]',
    answers_json TEXT NOT NULL DEFAULT '{}',
    score_ratio REAL,
    valid_count INTEGER NOT NULL DEFAULT 0,
    total_count INTEGER NOT NULL DEFAULT 0,
    topic_breakdown_json TEXT NOT NULL DEFAULT '{}',
    started_at TEXT NOT NULL,
    completed_at TEXT,
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);

-- ----------------------------------------------------------------------------
-- Indexes
-- ----------------------------------------------------------------------------

CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_problem ON sessions(problem_id);
CREATE INDEX IF NOT EXISTS idx_turns_session ON turns(session_id, turn_no);
CREATE INDEX IF NOT EXISTS idx_evaluations_subject_level ON evaluations(subject, understanding_level);
CREATE INDEX IF NOT EXISTS idx_auth_sessions_user ON auth_sessions(user_id, revoked);
CREATE INDEX IF NOT EXISTS idx_classes_teacher ON classes(teacher_id);
CREATE INDEX IF NOT EXISTS idx_enrollments_student ON class_enrollments(student_id);
CREATE INDEX IF NOT EXISTS idx_exam_attempts_user ON exam_attempts(user_id, exam_id);
CREATE INDEX IF NOT EXISTS idx_item_responses_user_topic ON exam_item_responses(user_id, subject, topic);
CREATE INDEX IF NOT EXISTS idx_fsrs_user_due ON fsrs_cards(user_id, subject, due_at);
CREATE INDEX IF NOT EXISTS idx_comp_tests_user_subject ON comprehensive_tests(user_id, subject);
