BEGIN;
CREATE TABLE organizations (
	id BIGINT GENERATED ALWAYS AS IDENTITY, 
	created TIMESTAMP WITH TIME ZONE NOT NULL, 
	version INTEGER NOT NULL, 
	name VARCHAR, 
	PRIMARY KEY (id), 
	UNIQUE (name)
);

CREATE TABLE users (
	id BIGINT GENERATED ALWAYS AS IDENTITY, 
	org BIGINT NOT NULL, 
	created TIMESTAMP WITH TIME ZONE NOT NULL, 
	version INTEGER NOT NULL, 
	login VARCHAR, 
	name VARCHAR, 
	password VARCHAR, 
	role VARCHAR, 
	status VARCHAR, 
	PRIMARY KEY (id), 
	UNIQUE (org, login), 
	FOREIGN KEY(org) REFERENCES organizations (id), 
	UNIQUE (org, id)
);

CREATE INDEX ix_users_org ON users (org);

CREATE TABLE students (
	id BIGINT GENERATED ALWAYS AS IDENTITY, 
	org BIGINT NOT NULL, 
	created TIMESTAMP WITH TIME ZONE NOT NULL, 
	version INTEGER NOT NULL, 
	name VARCHAR, 
	number VARCHAR, 
	grade VARCHAR, 
	book VARCHAR, 
	stage VARCHAR, 
	subject VARCHAR, 
	status VARCHAR, 
	info JSON, 
	PRIMARY KEY (id), 
	UNIQUE (org, number), 
	FOREIGN KEY(org) REFERENCES organizations (id), 
	UNIQUE (org, id)
);

CREATE INDEX ix_students_org ON students (org);

CREATE TABLE catalog (
	id BIGINT GENERATED ALWAYS AS IDENTITY, 
	org BIGINT NOT NULL, 
	created TIMESTAMP WITH TIME ZONE NOT NULL, 
	version INTEGER NOT NULL, 
	kind VARCHAR, 
	name VARCHAR, 
	parent BIGINT, 
	stage VARCHAR, 
	subject VARCHAR, 
	grade VARCHAR, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org) REFERENCES organizations (id), 
	UNIQUE (org, id)
);

CREATE INDEX ix_catalog_org ON catalog (org);

CREATE TABLE model_configs (
	id BIGINT GENERATED ALWAYS AS IDENTITY, 
	org BIGINT NOT NULL, 
	created TIMESTAMP WITH TIME ZONE NOT NULL, 
	version INTEGER NOT NULL, 
	name VARCHAR, 
	key VARCHAR, 
	enabled BOOLEAN, 
	data JSON, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org) REFERENCES organizations (id), 
	UNIQUE (org, id)
);

CREATE INDEX ix_model_configs_org ON model_configs (org);

CREATE TABLE sessions (
	id BIGINT GENERATED ALWAYS AS IDENTITY, 
	org BIGINT NOT NULL, 
	created TIMESTAMP WITH TIME ZONE NOT NULL, 
	version INTEGER NOT NULL, 
	"user" BIGINT NOT NULL, 
	digest VARCHAR, 
	expires BIGINT, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org) REFERENCES organizations (id), 
	FOREIGN KEY("user") REFERENCES users (id), 
	UNIQUE (digest), 
	UNIQUE (org, id), 
	FOREIGN KEY(org, "user") REFERENCES users (org, id)
);

CREATE INDEX ix_sessions_org ON sessions (org);

CREATE INDEX ix_sessions_user ON sessions ("user");

CREATE TABLE teacher_assignments (
	id BIGINT GENERATED ALWAYS AS IDENTITY, 
	org BIGINT NOT NULL, 
	created TIMESTAMP WITH TIME ZONE NOT NULL, 
	version INTEGER NOT NULL, 
	teacher BIGINT NOT NULL, 
	student BIGINT NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (student, teacher), 
	FOREIGN KEY(org) REFERENCES organizations (id), 
	FOREIGN KEY(teacher) REFERENCES users (id), 
	FOREIGN KEY(student) REFERENCES students (id), 
	UNIQUE (org, id), 
	FOREIGN KEY(org, teacher) REFERENCES users (org, id), 
	FOREIGN KEY(org, student) REFERENCES students (org, id)
);

CREATE INDEX ix_teacher_assignments_student ON teacher_assignments (student);

CREATE INDEX ix_teacher_assignments_org ON teacher_assignments (org);

CREATE INDEX ix_teacher_assignments_teacher ON teacher_assignments (teacher);

CREATE TABLE class_records (
	id BIGINT GENERATED ALWAYS AS IDENTITY, 
	org BIGINT NOT NULL, 
	created TIMESTAMP WITH TIME ZONE NOT NULL, 
	version INTEGER NOT NULL, 
	student BIGINT NOT NULL, 
	owner BIGINT NOT NULL, 
	data JSON, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org) REFERENCES organizations (id), 
	FOREIGN KEY(student) REFERENCES students (id), 
	FOREIGN KEY(owner) REFERENCES users (id), 
	UNIQUE (org, id), 
	FOREIGN KEY(org, owner) REFERENCES users (org, id), 
	FOREIGN KEY(org, student) REFERENCES students (org, id)
);

CREATE INDEX ix_class_records_owner ON class_records (owner);

CREATE INDEX ix_class_records_org ON class_records (org);

CREATE INDEX ix_class_records_student ON class_records (student);

CREATE TABLE files (
	id BIGINT GENERATED ALWAYS AS IDENTITY, 
	org BIGINT NOT NULL, 
	created TIMESTAMP WITH TIME ZONE NOT NULL, 
	version INTEGER NOT NULL, 
	owner BIGINT NOT NULL, 
	student BIGINT, 
	mime VARCHAR, 
	sha VARCHAR, 
	name VARCHAR, 
	public BOOLEAN, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org) REFERENCES organizations (id), 
	FOREIGN KEY(owner) REFERENCES users (id), 
	FOREIGN KEY(student) REFERENCES students (id), 
	UNIQUE (org, id), 
	FOREIGN KEY(org, owner) REFERENCES users (org, id), 
	FOREIGN KEY(org, student) REFERENCES students (org, id)
);

CREATE INDEX ix_files_owner ON files (owner);

CREATE INDEX ix_files_student ON files (student);

CREATE INDEX ix_files_org ON files (org);

CREATE TABLE import_batches (
	id BIGINT GENERATED ALWAYS AS IDENTITY, 
	org BIGINT NOT NULL, 
	created TIMESTAMP WITH TIME ZONE NOT NULL, 
	version INTEGER NOT NULL, 
	owner BIGINT NOT NULL, 
	state VARCHAR, 
	data JSON, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org) REFERENCES organizations (id), 
	FOREIGN KEY(owner) REFERENCES users (id), 
	UNIQUE (org, id), 
	FOREIGN KEY(org, owner) REFERENCES users (org, id)
);

CREATE INDEX ix_import_batches_owner ON import_batches (owner);

CREATE INDEX ix_import_batches_org ON import_batches (org);

CREATE TABLE questions (
	id BIGINT GENERATED ALWAYS AS IDENTITY, 
	org BIGINT NOT NULL, 
	created TIMESTAMP WITH TIME ZONE NOT NULL, 
	version INTEGER NOT NULL, 
	owner BIGINT NOT NULL, 
	public BOOLEAN, 
	external VARCHAR, 
	state VARCHAR, 
	stem TEXT, 
	kind VARCHAR, 
	level VARCHAR, 
	grade VARCHAR, 
	book VARCHAR, 
	chapter VARCHAR, 
	subject VARCHAR, 
	data JSON, 
	PRIMARY KEY (id), 
	UNIQUE (org, external), 
	FOREIGN KEY(org) REFERENCES organizations (id), 
	FOREIGN KEY(owner) REFERENCES users (id), 
	UNIQUE (org, id), 
	FOREIGN KEY(org, owner) REFERENCES users (org, id)
);

CREATE INDEX ix_questions_kind ON questions (kind);

CREATE INDEX ix_bank_filters ON questions (org, state, grade, book, chapter, kind, level);

CREATE INDEX ix_questions_public ON questions (public);

CREATE INDEX ix_questions_owner ON questions (owner);

CREATE INDEX ix_questions_state ON questions (state);

CREATE INDEX ix_questions_org ON questions (org);

CREATE TABLE drafts (
	id BIGINT GENERATED ALWAYS AS IDENTITY, 
	org BIGINT NOT NULL, 
	created TIMESTAMP WITH TIME ZONE NOT NULL, 
	version INTEGER NOT NULL, 
	owner BIGINT NOT NULL, 
	data JSON, 
	state VARCHAR, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org) REFERENCES organizations (id), 
	FOREIGN KEY(owner) REFERENCES users (id), 
	UNIQUE (org, id), 
	FOREIGN KEY(org, owner) REFERENCES users (org, id)
);

CREATE INDEX ix_drafts_org ON drafts (org);

CREATE INDEX ix_drafts_owner ON drafts (owner);

CREATE TABLE mistakes (
	id BIGINT GENERATED ALWAYS AS IDENTITY, 
	org BIGINT NOT NULL, 
	created TIMESTAMP WITH TIME ZONE NOT NULL, 
	version INTEGER NOT NULL, 
	student BIGINT NOT NULL, 
	origin VARCHAR, 
	data JSON, 
	status VARCHAR, 
	due VARCHAR, 
	streak INTEGER, 
	active BOOLEAN, 
	PRIMARY KEY (id), 
	UNIQUE (student, origin), 
	FOREIGN KEY(org) REFERENCES organizations (id), 
	FOREIGN KEY(student) REFERENCES students (id), 
	UNIQUE (org, id), 
	FOREIGN KEY(org, student) REFERENCES students (org, id)
);

CREATE INDEX ix_mistakes_student ON mistakes (student);

CREATE INDEX ix_mistakes_due ON mistakes (due);

CREATE INDEX ix_mistakes_org ON mistakes (org);

CREATE INDEX ix_review_due ON mistakes (student, active, due);

CREATE TABLE resources (
	id BIGINT GENERATED ALWAYS AS IDENTITY, 
	org BIGINT NOT NULL, 
	created TIMESTAMP WITH TIME ZONE NOT NULL, 
	version INTEGER NOT NULL, 
	owner BIGINT NOT NULL, 
	kind VARCHAR, 
	name VARCHAR, 
	stage VARCHAR, 
	feature VARCHAR, 
	public BOOLEAN, 
	enabled BOOLEAN, 
	data JSON, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org) REFERENCES organizations (id), 
	FOREIGN KEY(owner) REFERENCES users (id), 
	UNIQUE (org, id), 
	FOREIGN KEY(org, owner) REFERENCES users (org, id)
);

CREATE INDEX ix_resources_org ON resources (org);

CREATE INDEX ix_resources_owner ON resources (owner);

CREATE TABLE jobs (
	id BIGINT GENERATED ALWAYS AS IDENTITY, 
	org BIGINT NOT NULL, 
	created TIMESTAMP WITH TIME ZONE NOT NULL, 
	version INTEGER NOT NULL, 
	owner BIGINT NOT NULL, 
	student BIGINT, 
	feature VARCHAR, 
	state VARCHAR, 
	error VARCHAR, 
	data JSON, 
	result JSON, 
	lease BIGINT, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org) REFERENCES organizations (id), 
	FOREIGN KEY(owner) REFERENCES users (id), 
	FOREIGN KEY(student) REFERENCES students (id), 
	UNIQUE (org, id), 
	FOREIGN KEY(org, student) REFERENCES students (org, id), 
	FOREIGN KEY(org, owner) REFERENCES users (org, id)
);

CREATE INDEX ix_jobs_student ON jobs (student);

CREATE INDEX ix_queue ON jobs (state, lease);

CREATE INDEX ix_jobs_org ON jobs (org);

CREATE INDEX ix_jobs_owner ON jobs (owner);

CREATE TABLE audit_logs (
	id BIGINT GENERATED ALWAYS AS IDENTITY, 
	org BIGINT NOT NULL, 
	created TIMESTAMP WITH TIME ZONE NOT NULL, 
	version INTEGER NOT NULL, 
	owner BIGINT NOT NULL, 
	action VARCHAR, 
	target VARCHAR, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org) REFERENCES organizations (id), 
	FOREIGN KEY(owner) REFERENCES users (id), 
	UNIQUE (org, id), 
	FOREIGN KEY(org, owner) REFERENCES users (org, id)
);

CREATE INDEX ix_audit_logs_owner ON audit_logs (owner);

CREATE INDEX ix_audit_logs_org ON audit_logs (org);

CREATE TABLE idempotency (
	id BIGINT GENERATED ALWAYS AS IDENTITY, 
	org BIGINT NOT NULL, 
	created TIMESTAMP WITH TIME ZONE NOT NULL, 
	version INTEGER NOT NULL, 
	owner BIGINT NOT NULL, 
	key VARCHAR, 
	digest VARCHAR, 
	data JSON, 
	PRIMARY KEY (id), 
	UNIQUE (owner, key), 
	FOREIGN KEY(org) REFERENCES organizations (id), 
	FOREIGN KEY(owner) REFERENCES users (id), 
	UNIQUE (org, id), 
	FOREIGN KEY(org, owner) REFERENCES users (org, id)
);

CREATE INDEX ix_idempotency_org ON idempotency (org);

CREATE INDEX ix_idempotency_owner ON idempotency (owner);

CREATE TABLE question_versions (
	id BIGINT GENERATED ALWAYS AS IDENTITY, 
	org BIGINT NOT NULL, 
	created TIMESTAMP WITH TIME ZONE NOT NULL, 
	version INTEGER NOT NULL, 
	question BIGINT NOT NULL, 
	batch BIGINT, 
	data JSON, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org) REFERENCES organizations (id), 
	FOREIGN KEY(question) REFERENCES questions (id), 
	FOREIGN KEY(batch) REFERENCES import_batches (id), 
	UNIQUE (org, id), 
	FOREIGN KEY(org, question) REFERENCES questions (org, id), 
	FOREIGN KEY(org, batch) REFERENCES import_batches (org, id)
);

CREATE INDEX ix_question_versions_question ON question_versions (question);

CREATE INDEX ix_question_versions_org ON question_versions (org);

CREATE INDEX ix_question_versions_batch ON question_versions (batch);

CREATE TABLE paper_versions (
	id BIGINT GENERATED ALWAYS AS IDENTITY, 
	org BIGINT NOT NULL, 
	created TIMESTAMP WITH TIME ZONE NOT NULL, 
	version INTEGER NOT NULL, 
	owner BIGINT NOT NULL, 
	student BIGINT NOT NULL, 
	draft BIGINT NOT NULL, 
	data JSON, 
	status VARCHAR, 
	review JSON, 
	score NUMERIC(9, 2), 
	PRIMARY KEY (id), 
	UNIQUE (draft), 
	FOREIGN KEY(org) REFERENCES organizations (id), 
	FOREIGN KEY(owner) REFERENCES users (id), 
	FOREIGN KEY(student) REFERENCES students (id), 
	FOREIGN KEY(draft) REFERENCES drafts (id), 
	UNIQUE (org, id), 
	FOREIGN KEY(org, draft) REFERENCES drafts (org, id), 
	FOREIGN KEY(org, owner) REFERENCES users (org, id), 
	FOREIGN KEY(org, student) REFERENCES students (org, id)
);

CREATE INDEX ix_paper_versions_owner ON paper_versions (owner);

CREATE INDEX ix_paper_versions_draft ON paper_versions (draft);

CREATE INDEX ix_paper_versions_org ON paper_versions (org);

CREATE INDEX ix_paper_versions_student ON paper_versions (student);

CREATE INDEX ix_attempt ON paper_versions (student, status);

CREATE TABLE resource_versions (
	id BIGINT GENERATED ALWAYS AS IDENTITY, 
	org BIGINT NOT NULL, 
	created TIMESTAMP WITH TIME ZONE NOT NULL, 
	version INTEGER NOT NULL, 
	resource BIGINT NOT NULL, 
	data JSON, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org) REFERENCES organizations (id), 
	FOREIGN KEY(resource) REFERENCES resources (id), 
	UNIQUE (org, id), 
	FOREIGN KEY(org, resource) REFERENCES resources (org, id)
);

CREATE INDEX ix_resource_versions_resource ON resource_versions (resource);

CREATE INDEX ix_resource_versions_org ON resource_versions (org);

CREATE TABLE model_calls (
	id BIGINT GENERATED ALWAYS AS IDENTITY, 
	org BIGINT NOT NULL, 
	created TIMESTAMP WITH TIME ZONE NOT NULL, 
	version INTEGER NOT NULL, 
	owner BIGINT NOT NULL, 
	job BIGINT NOT NULL, 
	model BIGINT NOT NULL, 
	receipt VARCHAR, 
	feature VARCHAR, 
	input INTEGER, 
	output INTEGER, 
	cost NUMERIC(20, 8), 
	PRIMARY KEY (id), 
	UNIQUE (model, receipt), 
	FOREIGN KEY(org) REFERENCES organizations (id), 
	FOREIGN KEY(owner) REFERENCES users (id), 
	FOREIGN KEY(job) REFERENCES jobs (id), 
	FOREIGN KEY(model) REFERENCES model_configs (id), 
	UNIQUE (org, id), 
	FOREIGN KEY(org, model) REFERENCES model_configs (org, id), 
	FOREIGN KEY(org, job) REFERENCES jobs (org, id), 
	FOREIGN KEY(org, owner) REFERENCES users (org, id)
);

CREATE INDEX ix_model_calls_org ON model_calls (org);

CREATE INDEX ix_model_calls_model ON model_calls (model);

CREATE INDEX ix_model_calls_owner ON model_calls (owner);

CREATE INDEX ix_model_calls_job ON model_calls (job);

CREATE TABLE diagnoses (
	id BIGINT GENERATED ALWAYS AS IDENTITY, 
	org BIGINT NOT NULL, 
	created TIMESTAMP WITH TIME ZONE NOT NULL, 
	version INTEGER NOT NULL, 
	student BIGINT NOT NULL, 
	job BIGINT NOT NULL, 
	baseline BOOLEAN, 
	data JSON, 
	PRIMARY KEY (id), 
	UNIQUE (job), 
	FOREIGN KEY(org) REFERENCES organizations (id), 
	FOREIGN KEY(student) REFERENCES students (id), 
	FOREIGN KEY(job) REFERENCES jobs (id), 
	UNIQUE (org, id), 
	FOREIGN KEY(org, student) REFERENCES students (org, id), 
	FOREIGN KEY(org, job) REFERENCES jobs (org, id)
);

CREATE INDEX ix_diagnoses_student ON diagnoses (student);

CREATE INDEX ix_diagnoses_job ON diagnoses (job);

CREATE INDEX ix_diagnoses_org ON diagnoses (org);

CREATE TABLE grading_revisions (
	id BIGINT GENERATED ALWAYS AS IDENTITY, 
	org BIGINT NOT NULL, 
	created TIMESTAMP WITH TIME ZONE NOT NULL, 
	version INTEGER NOT NULL, 
	owner BIGINT NOT NULL, 
	paper BIGINT NOT NULL, 
	data JSON, 
	PRIMARY KEY (id), 
	FOREIGN KEY(org) REFERENCES organizations (id), 
	FOREIGN KEY(owner) REFERENCES users (id), 
	FOREIGN KEY(paper) REFERENCES paper_versions (id), 
	UNIQUE (org, id), 
	FOREIGN KEY(org, paper) REFERENCES paper_versions (org, id), 
	FOREIGN KEY(org, owner) REFERENCES users (org, id)
);

CREATE INDEX ix_grading_revisions_org ON grading_revisions (org);

CREATE INDEX ix_grading_revisions_owner ON grading_revisions (owner);

CREATE INDEX ix_grading_revisions_paper ON grading_revisions (paper);

CREATE TABLE focus_items (
	id BIGINT GENERATED ALWAYS AS IDENTITY, 
	org BIGINT NOT NULL, 
	created TIMESTAMP WITH TIME ZONE NOT NULL, 
	version INTEGER NOT NULL, 
	student BIGINT NOT NULL, 
	paper BIGINT NOT NULL, 
	position INTEGER, 
	data JSON, 
	PRIMARY KEY (id), 
	UNIQUE (paper, position), 
	FOREIGN KEY(org) REFERENCES organizations (id), 
	FOREIGN KEY(student) REFERENCES students (id), 
	FOREIGN KEY(paper) REFERENCES paper_versions (id), 
	UNIQUE (org, id), 
	FOREIGN KEY(org, paper) REFERENCES paper_versions (org, id), 
	FOREIGN KEY(org, student) REFERENCES students (org, id)
);

CREATE INDEX ix_focus_items_org ON focus_items (org);

CREATE INDEX ix_focus_items_paper ON focus_items (paper);

CREATE INDEX ix_focus_items_student ON focus_items (student);
COMMIT;
