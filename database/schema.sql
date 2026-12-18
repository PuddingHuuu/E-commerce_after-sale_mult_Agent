-- ============================================================
-- 橙心售后 · 完整 MySQL 8 表结构
-- 说明：
--   1. 本脚本创建后端运行所需的全部表，可重复执行；
--   2. 后端启动时也会自动 create_all 并写入演示账号与演示数据；
--   3. 订单种子数据可另行执行 seed_orders_50.sql；
--   4. DeepSeek 配置放在根目录 .env，不要提交到 Git。
-- ============================================================

SET NAMES utf8mb4;

CREATE DATABASE IF NOT EXISTS after_sale_agent
  DEFAULT CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci;

USE after_sale_agent;

-- products
CREATE TABLE IF NOT EXISTS products (
	id BIGINT UNSIGNED NOT NULL,
	name VARCHAR(200) NOT NULL,
	category VARCHAR(32) NOT NULL,
	brand VARCHAR(64),
	description TEXT,
	attributes JSON,
	warranty_months INTEGER NOT NULL DEFAULT 12,
	is_special_category TINYINT(1) NOT NULL DEFAULT 0,
	after_sale_note VARCHAR(500),
	status VARCHAR(16) NOT NULL DEFAULT 'active',
	created_at DATETIME NOT NULL,
	updated_at DATETIME NOT NULL,
	PRIMARY KEY (id),
  KEY `ix_products_category` (`category`),
  KEY `ix_products_special` (`is_special_category`),
  KEY `ix_products_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- product_skus
CREATE TABLE IF NOT EXISTS product_skus (
	id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
	product_id BIGINT UNSIGNED NOT NULL,
	sku_id VARCHAR(64) NOT NULL,
	spec VARCHAR(200),
	price NUMERIC(12, 2) NOT NULL,
	status VARCHAR(16) NOT NULL DEFAULT 'active',
	created_at DATETIME NOT NULL,
	updated_at DATETIME NOT NULL,
	PRIMARY KEY (id),
  UNIQUE KEY `uq_product_skus_sku_id` (`sku_id`),
  KEY `ix_product_skus_product_id` (`product_id`),
  CONSTRAINT fk_product_skus_product FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- orders
CREATE TABLE IF NOT EXISTS orders (
	id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, 
	order_no VARCHAR(32) NOT NULL, 
	user_id BIGINT NOT NULL, 
	shop_id BIGINT NOT NULL, 
	order_status VARCHAR(32) NOT NULL, 
	payment_status VARCHAR(32) NOT NULL, 
	shipping_status VARCHAR(32) NOT NULL, 
	after_sale_status VARCHAR(32) NOT NULL, 
	currency VARCHAR(3) NOT NULL, 
	goods_amount NUMERIC(12, 2) NOT NULL, 
	discount_amount NUMERIC(12, 2) NOT NULL, 
	freight_amount NUMERIC(12, 2) NOT NULL, 
	payable_amount NUMERIC(12, 2) NOT NULL, 
	paid_amount NUMERIC(12, 2) NOT NULL, 
	refund_amount NUMERIC(12, 2) NOT NULL, 
	payment_method VARCHAR(20), 
	order_source VARCHAR(24) NOT NULL, 
	buyer_note VARCHAR(500), 
	cancel_reason VARCHAR(200), 
	receiver_name VARCHAR(50) NOT NULL, 
	receiver_phone VARCHAR(30) NOT NULL, 
	receiver_province VARCHAR(50) NOT NULL, 
	receiver_city VARCHAR(50) NOT NULL, 
	receiver_district VARCHAR(50) NOT NULL, 
	receiver_address VARCHAR(255) NOT NULL, 
	logistics_company VARCHAR(50), 
	tracking_no VARCHAR(64), 
	item_count INTEGER NOT NULL, 
	paid_at DATETIME, 
	shipped_at DATETIME, 
	received_at DATETIME, 
	completed_at DATETIME, 
	cancelled_at DATETIME, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	version INTEGER NOT NULL, 
	PRIMARY KEY (id),
  UNIQUE KEY `ix_orders_order_no` (`order_no`),
  KEY `ix_orders_order_status` (`order_status`),
  KEY `ix_orders_shop_id` (`shop_id`),
  KEY `ix_orders_user_id` (`user_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- users
CREATE TABLE IF NOT EXISTS users (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	`role` VARCHAR(16) NOT NULL, 
	login_name VARCHAR(64) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	display_name VARCHAR(80) NOT NULL, 
	phone VARCHAR(30), 
	status VARCHAR(16) NOT NULL, 
	created_at DATETIME NOT NULL, 
	last_login_at DATETIME, 
	PRIMARY KEY (id), 
	CONSTRAINT uk_users_role_login_name UNIQUE (`role`, login_name),
  KEY `ix_users_login_name` (`login_name`),
  KEY `ix_users_role` (`role`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- auth_sessions
CREATE TABLE IF NOT EXISTS auth_sessions (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	user_id BIGINT NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	`role` VARCHAR(16) NOT NULL, 
	expires_at DATETIME NOT NULL, 
	revoked_at DATETIME, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
  KEY `ix_auth_sessions_expires_at` (`expires_at`),
  UNIQUE KEY `ix_auth_sessions_token_hash` (`token_hash`),
  KEY `ix_auth_sessions_user_id` (`user_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- merchants
CREATE TABLE IF NOT EXISTS merchants (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	user_id BIGINT NOT NULL, 
	store_name VARCHAR(120) NOT NULL, 
	contact_name VARCHAR(80), 
	phone VARCHAR(30), 
	status VARCHAR(16) NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (user_id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- order_items
CREATE TABLE IF NOT EXISTS order_items (
	id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, 
	order_id BIGINT UNSIGNED NOT NULL, 
	product_id BIGINT, 
	sku_id VARCHAR(64), 
	product_name VARCHAR(200) NOT NULL, 
	sku_spec VARCHAR(200), 
	unit_price NUMERIC(12, 2) NOT NULL, 
	quantity INTEGER NOT NULL, 
	item_amount NUMERIC(12, 2) NOT NULL, 
	discount_amount NUMERIC(12, 2) NOT NULL, 
	pay_amount NUMERIC(12, 2) NOT NULL, 
	refund_quantity INTEGER NOT NULL, 
	refund_amount NUMERIC(12, 2) NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(order_id) REFERENCES orders (id) ON DELETE CASCADE,
  KEY `ix_order_items_order_id` (`order_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- conversations
CREATE TABLE IF NOT EXISTS conversations (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	customer_id BIGINT NOT NULL, 
	order_id BIGINT UNSIGNED, 
	status VARCHAR(20) NOT NULL, 
	assigned_agent_id BIGINT, 
	merchant_id BIGINT, 
	merchant_invited_at DATETIME, 
	merchant_invited_by BIGINT, 
	last_message VARCHAR(500), 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	closed_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(customer_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(order_id) REFERENCES orders (id) ON DELETE SET NULL, 
	FOREIGN KEY(assigned_agent_id) REFERENCES users (id) ON DELETE SET NULL, 
	FOREIGN KEY(merchant_id) REFERENCES merchants (id) ON DELETE SET NULL, 
	FOREIGN KEY(merchant_invited_by) REFERENCES users (id) ON DELETE SET NULL,
  KEY `ix_conversations_assigned_agent_id` (`assigned_agent_id`),
  KEY `ix_conversations_customer_id` (`customer_id`),
  KEY `ix_conversations_merchant_id` (`merchant_id`),
  KEY `ix_conversations_order_id` (`order_id`),
  KEY `ix_conversations_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- conversation_messages
CREATE TABLE IF NOT EXISTS conversation_messages (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	conversation_id BIGINT NOT NULL, 
	sender_type VARCHAR(16) NOT NULL, 
	sender_id BIGINT, 
	content TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(conversation_id) REFERENCES conversations (id) ON DELETE CASCADE,
  KEY `ix_conversation_messages_conversation_id` (`conversation_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- tickets
CREATE TABLE IF NOT EXISTS tickets (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	ticket_no VARCHAR(32) NOT NULL, 
	customer_id BIGINT NOT NULL, 
	order_id BIGINT UNSIGNED NOT NULL, 
	conversation_id BIGINT, 
	subject VARCHAR(200) NOT NULL, 
	description TEXT NOT NULL, 
	expected_resolution VARCHAR(500),
	target_spec VARCHAR(200),
	category VARCHAR(32),
	problem_type VARCHAR(32),
	ticket_type VARCHAR(32),
	resolution VARCHAR(32),
	return_tracking_no VARCHAR(64),
	operator_note TEXT,
	workflow_step INTEGER NOT NULL DEFAULT 0,
	workflow_history JSON,
	confidence FLOAT,
	status VARCHAR(32) NOT NULL,
	priority VARCHAR(16) NOT NULL, 
	ai_reply TEXT,
	ai_result_json JSON,
	input_context_json JSON,
	escalation_reason VARCHAR(500),
	feedback_result VARCHAR(20), 
	feedback_reason VARCHAR(500), 
	assignee_id BIGINT, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	resolved_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(customer_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(order_id) REFERENCES orders (id) ON DELETE RESTRICT, 
	FOREIGN KEY(conversation_id) REFERENCES conversations (id) ON DELETE SET NULL, 
	FOREIGN KEY(assignee_id) REFERENCES users (id) ON DELETE SET NULL,
  KEY `ix_tickets_assignee_id` (`assignee_id`),
  KEY `ix_tickets_category` (`category`),
  KEY `ix_tickets_conversation_id` (`conversation_id`),
  KEY `ix_tickets_customer_id` (`customer_id`),
  KEY `ix_tickets_order_id` (`order_id`),
  KEY `ix_tickets_problem_type` (`problem_type`),
  KEY `ix_tickets_ticket_type` (`ticket_type`),
  KEY `ix_tickets_resolution` (`resolution`),
  KEY `ix_tickets_status` (`status`),
  UNIQUE KEY `ix_tickets_ticket_no` (`ticket_no`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ticket_order_items
CREATE TABLE IF NOT EXISTS ticket_order_items (
	ticket_id BIGINT NOT NULL,
	order_item_id BIGINT UNSIGNED NOT NULL,
	quantity INT,
	created_at DATETIME NOT NULL,
	PRIMARY KEY (ticket_id, order_item_id),
	FOREIGN KEY(ticket_id) REFERENCES tickets (id) ON DELETE CASCADE,
	FOREIGN KEY(order_item_id) REFERENCES order_items (id) ON DELETE CASCADE,
  KEY `ix_ticket_order_items_order_item_id` (`order_item_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ticket_executions
CREATE TABLE IF NOT EXISTS ticket_executions (
	id BIGINT NOT NULL AUTO_INCREMENT,
	ticket_id BIGINT NOT NULL,
	execution_type VARCHAR(32) NOT NULL,
	status VARCHAR(32) NOT NULL,
	plan_hash VARCHAR(64) NOT NULL,
	selected_item_ids JSON,
	selected_item_quantities JSON,
	planned_refund_amount NUMERIC(12, 2),
	actual_refund_amount NUMERIC(12, 2),
	return_tracking_no VARCHAR(64),
	return_carrier VARCHAR(64),
	return_deadline DATETIME,
	requested_at DATETIME NOT NULL,
	shipped_at DATETIME,
	received_at DATETIME,
	refunded_at DATETIME,
	failed_reason VARCHAR(500),
	audit_history JSON,
	created_at DATETIME NOT NULL,
	updated_at DATETIME NOT NULL,
	PRIMARY KEY (id),
	UNIQUE KEY `uq_ticket_executions_ticket_id` (`ticket_id`),
	KEY `ix_ticket_executions_execution_type` (`execution_type`),
	KEY `ix_ticket_executions_status` (`status`),
	FOREIGN KEY(ticket_id) REFERENCES tickets (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- merchant_confirmations
CREATE TABLE IF NOT EXISTS merchant_confirmations (
	id BIGINT NOT NULL AUTO_INCREMENT,
	ticket_id BIGINT NOT NULL,
	merchant_id BIGINT NOT NULL,
	order_item_id BIGINT UNSIGNED,
	change_type VARCHAR(20) NOT NULL DEFAULT 'spec',
	current_spec VARCHAR(200),
	requested_spec VARCHAR(200),
	accepted_spec VARCHAR(200),
	current_address VARCHAR(500),
	requested_address TEXT,
	accepted_address TEXT,
	status VARCHAR(20) NOT NULL,
	buyer_note TEXT,
	merchant_note TEXT,
	expires_at DATETIME,
	responded_at DATETIME,
	created_at DATETIME NOT NULL,
	updated_at DATETIME NOT NULL,
	PRIMARY KEY (id),
	UNIQUE KEY `uq_merchant_confirmations_ticket_id` (`ticket_id`),
	KEY `ix_merchant_confirmations_merchant_id` (`merchant_id`),
	KEY `ix_merchant_confirmations_order_item_id` (`order_item_id`),
	KEY `ix_merchant_confirmations_change_type` (`change_type`),
	KEY `ix_merchant_confirmations_status` (`status`),
	FOREIGN KEY(ticket_id) REFERENCES tickets (id) ON DELETE CASCADE,
	FOREIGN KEY(order_item_id) REFERENCES order_items (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ticket_agent_runs
CREATE TABLE IF NOT EXISTS ticket_agent_runs (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	ticket_id BIGINT NOT NULL, 
	agent_name VARCHAR(32) NOT NULL, 
	sequence INTEGER NOT NULL, 
	run_round INTEGER NOT NULL DEFAULT 1, 
	status VARCHAR(20) NOT NULL, 
	model_name VARCHAR(80), 
	prompt_version VARCHAR(32), 
	input_json JSON, 
	output_json JSON, 
	error_message VARCHAR(1000), 
	prompt_tokens INTEGER, 
	completion_tokens INTEGER, 
	duration_ms INTEGER, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(ticket_id) REFERENCES tickets (id) ON DELETE CASCADE,
  KEY `ix_ticket_agent_runs_ticket_id` (`ticket_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;


-- testset_runs
CREATE TABLE IF NOT EXISTS testset_runs (
	id BIGINT NOT NULL AUTO_INCREMENT,
	engine VARCHAR(16) NOT NULL DEFAULT 'quick',
	scope VARCHAR(16) NOT NULL DEFAULT 'full',
	total_cases INTEGER NOT NULL DEFAULT 0,
	passed INTEGER NOT NULL DEFAULT 0,
	pass_rate FLOAT NOT NULL DEFAULT 0,
	duration_ms INTEGER NOT NULL DEFAULT 0,
	prompt_tokens INTEGER NOT NULL DEFAULT 0,
	completion_tokens INTEGER NOT NULL DEFAULT 0,
	total_tokens INTEGER NOT NULL DEFAULT 0,
	llm_calls INTEGER NOT NULL DEFAULT 0,
	summary_json JSON,
	triggered_by BIGINT,
	operator_name VARCHAR(80),
	created_at DATETIME NOT NULL,
	PRIMARY KEY (id),
	KEY `ix_testset_runs_engine` (`engine`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- testset_case_results
CREATE TABLE IF NOT EXISTS testset_case_results (
	id BIGINT NOT NULL AUTO_INCREMENT,
	run_id BIGINT NOT NULL,
	case_id VARCHAR(64) NOT NULL,
	suite VARCHAR(32),
	issue_ref VARCHAR(128),
	text TEXT,
	phase VARCHAR(32),
	category VARCHAR(64),
	source VARCHAR(64),
	expected_problem_type VARCHAR(64),
	expected_action VARCHAR(64),
	allowed_ticket_types JSON,
	allowed_actions JSON,
	pred_problem_type VARCHAR(64),
	pred_action VARCHAR(64),
	pred_intent VARCHAR(32),
	entry_gate VARCHAR(16),
	confidence FLOAT,
	ticket_type VARCHAR(32),
	need_human BOOLEAN,
	policy_ref VARCHAR(64),
	reason TEXT,
	problem_ok BOOLEAN,
	action_ok BOOLEAN,
	passed BOOLEAN NOT NULL DEFAULT FALSE,
	error TEXT,
	duration_ms INTEGER NOT NULL DEFAULT 0,
	prompt_tokens INTEGER NOT NULL DEFAULT 0,
	completion_tokens INTEGER NOT NULL DEFAULT 0,
	total_tokens INTEGER NOT NULL DEFAULT 0,
	llm_calls INTEGER NOT NULL DEFAULT 0,
	extra_json JSON,
	created_at DATETIME NOT NULL,
	PRIMARY KEY (id),
	KEY `ix_testset_case_results_run_id` (`run_id`),
	KEY `ix_testset_case_results_case_id` (`case_id`),
	FOREIGN KEY(run_id) REFERENCES testset_runs (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
