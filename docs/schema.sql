-- Generado por scripts/export_schema.py (MySQL 8). No editar a mano.

CREATE TABLE categories (
	category_id CHAR(32) NOT NULL, 
	name VARCHAR(80) NOT NULL, 
	slug VARCHAR(80) NOT NULL, 
	is_active BOOL NOT NULL, 
	PRIMARY KEY (category_id), 
	UNIQUE (slug)
);

CREATE TABLE idempotency_records (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	consumer VARCHAR(64) NOT NULL, 
	endpoint VARCHAR(120) NOT NULL, 
	`key` VARCHAR(64) NOT NULL, 
	status_code INTEGER NOT NULL, 
	response_body JSON NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_idempotency UNIQUE (consumer, endpoint, `key`)
);

CREATE TABLE landing_sections (
	section_id CHAR(32) NOT NULL, 
	`key` VARCHAR(40) NOT NULL, 
	content JSON NOT NULL, 
	position INTEGER NOT NULL, 
	is_visible BOOL NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (section_id), 
	UNIQUE (`key`)
);

CREATE TABLE templates (
	template_id CHAR(32) NOT NULL, 
	name VARCHAR(80) NOT NULL, 
	origin VARCHAR(10) NOT NULL, 
	html MEDIUMTEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (template_id), 
	CONSTRAINT ck_template_origin CHECK (origin IN ('Incluida','Subida'))
);

CREATE TABLE users (
	user_id CHAR(32) NOT NULL, 
	email VARCHAR(254) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	display_name VARCHAR(80) NOT NULL, 
	`role` VARCHAR(10) NOT NULL, 
	is_active BOOL NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (user_id), 
	CONSTRAINT ck_user_role CHECK (role IN ('admin','usuario')), 
	UNIQUE (email)
);

CREATE TABLE vlogs (
	vlog_id CHAR(32) NOT NULL, 
	title VARCHAR(150) NOT NULL, 
	s3_key VARCHAR(300) NOT NULL, 
	duration_seconds INTEGER, 
	status VARCHAR(10) NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (vlog_id), 
	CONSTRAINT ck_vlog_status CHECK (status IN ('Borrador','Publicado')), 
	UNIQUE (s3_key)
);

CREATE TABLE authors (
	author_id CHAR(32) NOT NULL, 
	user_id CHAR(32), 
	display_name VARCHAR(80) NOT NULL, 
	bio TEXT, 
	is_active BOOL NOT NULL, 
	PRIMARY KEY (author_id), 
	UNIQUE (user_id), 
	FOREIGN KEY(user_id) REFERENCES users (user_id) ON DELETE SET NULL
);

CREATE TABLE articles (
	article_id CHAR(32) NOT NULL, 
	slug VARCHAR(80) NOT NULL, 
	title VARCHAR(150) NOT NULL, 
	summary VARCHAR(300), 
	body_markdown MEDIUMTEXT NOT NULL, 
	status VARCHAR(10) NOT NULL, 
	author_id CHAR(32) NOT NULL, 
	category_id CHAR(32) NOT NULL, 
	cover_image_url VARCHAR(500), 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	published_at DATETIME, 
	PRIMARY KEY (article_id), 
	CONSTRAINT ck_article_status CHECK (status IN ('DRAFT','PUBLISHED','ARCHIVED')), 
	CONSTRAINT ck_published_has_content CHECK (status = 'DRAFT' OR (length(trim(title)) > 0 AND length(trim(body_markdown)) > 0)), 
	CONSTRAINT ck_published_at_consistency CHECK ((status = 'DRAFT' AND published_at IS NULL) OR (status <> 'DRAFT' AND published_at IS NOT NULL)), 
	UNIQUE (slug), 
	FOREIGN KEY(author_id) REFERENCES authors (author_id) ON DELETE RESTRICT, 
	FOREIGN KEY(category_id) REFERENCES categories (category_id) ON DELETE RESTRICT
);

CREATE INDEX ix_articles_status_updated ON articles (status, updated_at);

CREATE TABLE comments (
	comment_id CHAR(32) NOT NULL, 
	article_id CHAR(32) NOT NULL, 
	user_id CHAR(32) NOT NULL, 
	body VARCHAR(2000) NOT NULL, 
	edited BOOL NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (comment_id), 
	FOREIGN KEY(article_id) REFERENCES articles (article_id) ON DELETE CASCADE, 
	FOREIGN KEY(user_id) REFERENCES users (user_id) ON DELETE CASCADE
);

CREATE INDEX ix_comments_user ON comments (user_id);

CREATE INDEX ix_comments_article_created ON comments (article_id, created_at);

CREATE TABLE page_views (
	view_id CHAR(32) NOT NULL, 
	visitor_hash VARCHAR(64) NOT NULL, 
	article_id CHAR(32), 
	path VARCHAR(300) NOT NULL, 
	duration_seconds INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (view_id), 
	FOREIGN KEY(article_id) REFERENCES articles (article_id) ON DELETE SET NULL
);

CREATE INDEX ix_page_views_article ON page_views (article_id);

CREATE INDEX ix_page_views_created ON page_views (created_at);
