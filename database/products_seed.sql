-- ============================================================
-- 商品信息库：商品主数据 + SKU
-- 可重复执行；已存在的商品/SKU 会按本脚本更新
-- 数据来源：database/products_seed.json
-- ============================================================

SET NAMES utf8mb4;
USE after_sale_agent;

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

INSERT INTO products
(id, name, category, brand, description, attributes, warranty_months, is_special_category, after_sale_note, status, created_at, updated_at)
VALUES
(1001, '无线降噪耳机', '数码', '橙心优选', '无线降噪耳机，规格：曜石黑 / 旗舰版。数码类商品。', CAST('{"sku_prefix": "DIGI", "price_tier": "中端"}' AS JSON), 12, 0, '数码类商品支持 7 天无理由（未拆封、未激活且不影响二次销售）；保修期内非人为损坏免费维修，人为损坏可付费维修。', 'active', NOW(), NOW()),
(1002, '5G 智能手机', '数码', '橙心优选', '5G 智能手机，规格：12GB+256GB / 星空蓝。数码类商品。', CAST('{"sku_prefix": "DIGI", "price_tier": "高端"}' AS JSON), 12, 0, '数码类商品支持 7 天无理由（未拆封、未激活且不影响二次销售）；保修期内非人为损坏免费维修，人为损坏可付费维修。', 'active', NOW(), NOW()),
(1003, '14 英寸轻薄笔记本', '数码', '橙心优选', '14 英寸轻薄笔记本，规格：16GB+512GB / 银灰。数码类商品。', CAST('{"sku_prefix": "DIGI", "price_tier": "高端"}' AS JSON), 12, 0, '数码类商品支持 7 天无理由（未拆封、未激活且不影响二次销售）；保修期内非人为损坏免费维修，人为损坏可付费维修。', 'active', NOW(), NOW()),
(1004, '智能运动手表', '数码', '橙心优选', '智能运动手表，规格：46mm / 曜黑。数码类商品。', CAST('{"sku_prefix": "DIGI", "price_tier": "高端"}' AS JSON), 12, 0, '数码类商品支持 7 天无理由（未拆封、未激活且不影响二次销售）；保修期内非人为损坏免费维修，人为损坏可付费维修。', 'active', NOW(), NOW()),
(1005, '20000mAh 快充充电宝', '数码', '橙心优选', '20000mAh 快充充电宝，规格：22.5W / 云白。数码类商品。', CAST('{"sku_prefix": "DIGI", "price_tier": "中端"}' AS JSON), 12, 0, '数码类商品支持 7 天无理由（未拆封、未激活且不影响二次销售）；保修期内非人为损坏免费维修，人为损坏可付费维修。', 'active', NOW(), NOW()),
(1006, '机械键盘', '数码', '橙心优选', '机械键盘，规格：87 键 / 茶轴。数码类商品。', CAST('{"sku_prefix": "DIGI", "price_tier": "中端"}' AS JSON), 12, 0, '数码类商品支持 7 天无理由（未拆封、未激活且不影响二次销售）；保修期内非人为损坏免费维修，人为损坏可付费维修。', 'active', NOW(), NOW()),
(1007, '人体工学无线鼠标', '数码', '橙心优选', '人体工学无线鼠标，规格：静音版 / 灰白。数码类商品。', CAST('{"sku_prefix": "DIGI", "price_tier": "入门"}' AS JSON), 12, 0, '数码类商品支持 7 天无理由（未拆封、未激活且不影响二次销售）；保修期内非人为损坏免费维修，人为损坏可付费维修。', 'active', NOW(), NOW()),
(1008, '27 英寸 2K 显示器', '数码', '橙心优选', '27 英寸 2K 显示器，规格：180Hz / IPS 屏。数码类商品。', CAST('{"sku_prefix": "DIGI", "price_tier": "高端"}' AS JSON), 12, 0, '数码类商品支持 7 天无理由（未拆封、未激活且不影响二次销售）；保修期内非人为损坏免费维修，人为损坏可付费维修。', 'active', NOW(), NOW()),
(1009, '智能触屏音箱', '数码', '橙心优选', '智能触屏音箱，规格：触屏版 / 浅灰。数码类商品。', CAST('{"sku_prefix": "DIGI", "price_tier": "中端"}' AS JSON), 12, 0, '数码类商品支持 7 天无理由（未拆封、未激活且不影响二次销售）；保修期内非人为损坏免费维修，人为损坏可付费维修。', 'active', NOW(), NOW()),
(1010, '4K 运动相机', '数码', '橙心优选', '4K 运动相机，规格：防水套装 / 标准版。数码类商品。', CAST('{"sku_prefix": "DIGI", "price_tier": "高端"}' AS JSON), 12, 0, '数码类商品支持 7 天无理由（未拆封、未激活且不影响二次销售）；保修期内非人为损坏免费维修，人为损坏可付费维修。', 'active', NOW(), NOW()),
(2001, '不锈钢真空保温杯', '家居', '橙心优选', '不锈钢真空保温杯，规格：500ml / 雾蓝。家居类商品。', CAST('{"sku_prefix": "HOME", "price_tier": "入门"}' AS JSON), 12, 0, '家居商品 7 天无理由需保持商品及包装完好；大件商品退货运费按实际情况协商。', 'active', NOW(), NOW()),
(2002, '记忆棉护颈枕', '家居', '橙心优选', '记忆棉护颈枕，规格：标准版 / 灰色。家居类商品。', CAST('{"sku_prefix": "HOME", "price_tier": "中端"}' AS JSON), 12, 0, '家居商品 7 天无理由需保持商品及包装完好；大件商品退货运费按实际情况协商。', 'active', NOW(), NOW()),
(2003, '全棉四件套', '家居', '橙心优选', '全棉四件套，规格：1.8m 床 / 雾灰。家居类商品。', CAST('{"sku_prefix": "HOME", "price_tier": "中端"}' AS JSON), 12, 0, '家居商品 7 天无理由需保持商品及包装完好；大件商品退货运费按实际情况协商。', 'active', NOW(), NOW()),
(2004, '超声波香薰机', '家居', '橙心优选', '超声波香薰机，规格：300ml / 原木色。家居类商品。', CAST('{"sku_prefix": "HOME", "price_tier": "中端"}' AS JSON), 12, 0, '家居商品 7 天无理由需保持商品及包装完好；大件商品退货运费按实际情况协商。', 'active', NOW(), NOW()),
(2005, '家用空气炸锅', '家居', '橙心优选', '家用空气炸锅，规格：5L / 智能款。家居类商品。', CAST('{"sku_prefix": "HOME", "price_tier": "中端"}' AS JSON), 12, 0, '家居商品 7 天无理由需保持商品及包装完好；大件商品退货运费按实际情况协商。', 'active', NOW(), NOW()),
(2006, 'IH 电饭煲', '家居', '橙心优选', 'IH 电饭煲，规格：4L / 智能预约。家居类商品。', CAST('{"sku_prefix": "HOME", "price_tier": "中端"}' AS JSON), 12, 0, '家居商品 7 天无理由需保持商品及包装完好；大件商品退货运费按实际情况协商。', 'active', NOW(), NOW()),
(2007, '负离子吹风机', '家居', '橙心优选', '负离子吹风机，规格：1600W / 樱花粉。家居类商品。', CAST('{"sku_prefix": "HOME", "price_tier": "中端"}' AS JSON), 12, 0, '家居商品 7 天无理由需保持商品及包装完好；大件商品退货运费按实际情况协商。', 'active', NOW(), NOW()),
(2008, '声波电动牙刷', '家居', '橙心优选', '声波电动牙刷，规格：珍珠白 / 基础款。家居类商品。', CAST('{"sku_prefix": "HOME", "price_tier": "中端"}' AS JSON), 12, 0, '家居商品 7 天无理由需保持商品及包装完好；大件商品退货运费按实际情况协商。', 'active', NOW(), NOW()),
(2009, '国 AA 级护眼台灯', '家居', '橙心优选', '国 AA 级护眼台灯，规格：白色 / 无极调光。家居类商品。', CAST('{"sku_prefix": "HOME", "price_tier": "中端"}' AS JSON), 12, 0, '家居商品 7 天无理由需保持商品及包装完好；大件商品退货运费按实际情况协商。', 'active', NOW(), NOW()),
(2010, '折叠收纳箱', '家居', '橙心优选', '折叠收纳箱，规格：66L / 米白。家居类商品。', CAST('{"sku_prefix": "HOME", "price_tier": "入门"}' AS JSON), 12, 0, '家居商品 7 天无理由需保持商品及包装完好；大件商品退货运费按实际情况协商。', 'active', NOW(), NOW()),
(3001, '纯棉基础 T 恤', '服饰', '橙心优选', '纯棉基础 T 恤，规格：黑色 / L。服饰类商品。', CAST('{"sku_prefix": "CLOTH", "price_tier": "入门"}' AS JSON), 3, 0, '服饰需吊牌完整、未洗涤，支持 7 天无理由；贴身衣物非质量问题不支持退换。', 'active', NOW(), NOW()),
(3002, '宽松连帽卫衣', '服饰', '橙心优选', '宽松连帽卫衣，规格：雾灰 / XL。服饰类商品。', CAST('{"sku_prefix": "CLOTH", "price_tier": "中端"}' AS JSON), 3, 0, '服饰需吊牌完整、未洗涤，支持 7 天无理由；贴身衣物非质量问题不支持退换。', 'active', NOW(), NOW()),
(3003, '轻量羽绒服', '服饰', '橙心优选', '轻量羽绒服，规格：米白 / M。服饰类商品。', CAST('{"sku_prefix": "CLOTH", "price_tier": "高端"}' AS JSON), 3, 0, '服饰需吊牌完整、未洗涤，支持 7 天无理由；贴身衣物非质量问题不支持退换。', 'active', NOW(), NOW()),
(3004, '直筒牛仔裤', '服饰', '橙心优选', '直筒牛仔裤，规格：深蓝 / 30。服饰类商品。', CAST('{"sku_prefix": "CLOTH", "price_tier": "中端"}' AS JSON), 3, 0, '服饰需吊牌完整、未洗涤，支持 7 天无理由；贴身衣物非质量问题不支持退换。', 'active', NOW(), NOW()),
(3005, '轻量跑步鞋', '运动', '橙心优选', '轻量跑步鞋，规格：黑色 / 42。运动类商品。', CAST('{"sku_prefix": "SPORT", "price_tier": "中端"}' AS JSON), 3, 0, '运动商品需保持完好、不影响二次销售；鞋类要求鞋底无磨损、吊牌完整。', 'active', NOW(), NOW()),
(3006, '高帮帆布鞋', '服饰', '橙心优选', '高帮帆布鞋，规格：米白 / 39。服饰类商品。', CAST('{"sku_prefix": "CLOTH", "price_tier": "中端"}' AS JSON), 3, 0, '服饰需吊牌完整、未洗涤，支持 7 天无理由；贴身衣物非质量问题不支持退换。', 'active', NOW(), NOW()),
(3007, '城市双肩包', '服饰', '橙心优选', '城市双肩包，规格：20L / 黑色。服饰类商品。', CAST('{"sku_prefix": "CLOTH", "price_tier": "中端"}' AS JSON), 3, 0, '服饰需吊牌完整、未洗涤，支持 7 天无理由；贴身衣物非质量问题不支持退换。', 'active', NOW(), NOW()),
(4001, '氨基酸洗面奶', '美妆', '橙心优选', '氨基酸洗面奶，规格：120g / 温和型。美妆类商品。', CAST('{"sku_prefix": "BEAUTY", "price_tier": "入门"}' AS JSON), 0, 0, '美妆商品拆封后非质量问题不支持退换；过敏等问题需提供凭证并按质量问题处理。', 'active', NOW(), NOW()),
(4002, '补水保湿面膜', '美妆', '橙心优选', '补水保湿面膜，规格：10 片装。美妆类商品。', CAST('{"sku_prefix": "BEAUTY", "price_tier": "入门"}' AS JSON), 0, 0, '美妆商品拆封后非质量问题不支持退换；过敏等问题需提供凭证并按质量问题处理。', 'active', NOW(), NOW()),
(4003, '修护面霜', '美妆', '橙心优选', '修护面霜，规格：50g / 滋润型。美妆类商品。', CAST('{"sku_prefix": "BEAUTY", "price_tier": "中端"}' AS JSON), 0, 0, '美妆商品拆封后非质量问题不支持退换；过敏等问题需提供凭证并按质量问题处理。', 'active', NOW(), NOW()),
(4004, '木质调淡香水', '美妆', '橙心优选', '木质调淡香水，规格：50ml。美妆类商品。', CAST('{"sku_prefix": "BEAUTY", "price_tier": "中端"}' AS JSON), 0, 0, '美妆商品拆封后非质量问题不支持退换；过敏等问题需提供凭证并按质量问题处理。', 'active', NOW(), NOW()),
(5001, '每日坚果礼盒', '食品', '橙心优选', '每日坚果礼盒，规格：30 袋装。食品类商品。', CAST('{"sku_prefix": "FOOD", "price_tier": "中端"}' AS JSON), 0, 1, '食品类商品非质量问题不支持退换；变质、异物、异味按质量问题处理。', 'active', NOW(), NOW()),
(5002, '精品挂耳咖啡', '食品', '橙心优选', '精品挂耳咖啡，规格：20 包 / 中度烘焙。食品类商品。', CAST('{"sku_prefix": "FOOD", "price_tier": "入门"}' AS JSON), 0, 1, '食品类商品非质量问题不支持退换；变质、异物、异味按质量问题处理。', 'active', NOW(), NOW()),
(5003, '全脂纯牛奶', '食品', '橙心优选', '全脂纯牛奶，规格：250ml × 24 盒。食品类商品。', CAST('{"sku_prefix": "FOOD", "price_tier": "入门"}' AS JSON), 0, 1, '食品类商品非质量问题不支持退换；变质、异物、异味按质量问题处理。', 'active', NOW(), NOW()),
(5004, '乳清蛋白粉', '食品', '橙心优选', '乳清蛋白粉，规格：香草味 / 1kg。食品类商品。', CAST('{"sku_prefix": "FOOD", "price_tier": "中端"}' AS JSON), 0, 1, '食品类商品非质量问题不支持退换；变质、异物、异味按质量问题处理。', 'active', NOW(), NOW()),
(6001, '婴儿纸尿裤', '母婴', '橙心优选', '婴儿纸尿裤，规格：L 码 / 48 片。母婴类商品。', CAST('{"sku_prefix": "BABY", "price_tier": "中端"}' AS JSON), 0, 0, '未拆封可 7 天无理由；拆封后非质量问题不支持退换，质量问题需提供凭证。', 'active', NOW(), NOW()),
(6002, '婴儿手口湿巾', '母婴', '橙心优选', '婴儿手口湿巾，规格：80 抽 × 6 包。母婴类商品。', CAST('{"sku_prefix": "BABY", "price_tier": "入门"}' AS JSON), 0, 0, '未拆封可 7 天无理由；拆封后非质量问题不支持退换，质量问题需提供凭证。', 'active', NOW(), NOW()),
(7001, '防滑瑜伽垫', '运动', '橙心优选', '防滑瑜伽垫，规格：183×61cm / 紫色。运动类商品。', CAST('{"sku_prefix": "SPORT", "price_tier": "入门"}' AS JSON), 3, 0, '运动商品需保持完好、不影响二次销售；鞋类要求鞋底无磨损、吊牌完整。', 'active', NOW(), NOW()),
(7002, '迷你筋膜枪', '运动', '橙心优选', '迷你筋膜枪，规格：便携款 / 灰色。运动类商品。', CAST('{"sku_prefix": "SPORT", "price_tier": "中端"}' AS JSON), 3, 0, '运动商品需保持完好、不影响二次销售；鞋类要求鞋底无磨损、吊牌完整。', 'active', NOW(), NOW()),
(7003, '碳素羽毛球拍', '运动', '橙心优选', '碳素羽毛球拍，规格：4U / 单拍。运动类商品。', CAST('{"sku_prefix": "SPORT", "price_tier": "中端"}' AS JSON), 3, 0, '运动商品需保持完好、不影响二次销售；鞋类要求鞋底无磨损、吊牌完整。', 'active', NOW(), NOW()),
(7004, '三合一户外冲锋衣', '运动', '橙心优选', '三合一户外冲锋衣，规格：男款 L / 黑色。运动类商品。', CAST('{"sku_prefix": "SPORT", "price_tier": "中端"}' AS JSON), 3, 0, '运动商品需保持完好、不影响二次销售；鞋类要求鞋底无磨损、吊牌完整。', 'active', NOW(), NOW())
ON DUPLICATE KEY UPDATE
	name=VALUES(name), category=VALUES(category), brand=VALUES(brand),
	description=VALUES(description), attributes=VALUES(attributes),
	warranty_months=VALUES(warranty_months), is_special_category=VALUES(is_special_category),
	after_sale_note=VALUES(after_sale_note), status=VALUES(status), updated_at=NOW();

INSERT INTO product_skus
(product_id, sku_id, spec, price, status, created_at, updated_at)
VALUES
(1001, 'DIGI-EAR-001', '曜石黑 / 旗舰版', 399.00, 'active', NOW(), NOW()),
(1002, 'DIGI-PHONE-001', '12GB+256GB / 星空蓝', 3299.00, 'active', NOW(), NOW()),
(1003, 'DIGI-LAPTOP-001', '16GB+512GB / 银灰', 4999.00, 'active', NOW(), NOW()),
(1004, 'DIGI-WATCH-001', '46mm / 曜黑', 899.00, 'active', NOW(), NOW()),
(1005, 'DIGI-POWER-001', '22.5W / 云白', 129.00, 'active', NOW(), NOW()),
(1006, 'DIGI-KEYBOARD-001', '87 键 / 茶轴', 329.00, 'active', NOW(), NOW()),
(1007, 'DIGI-MOUSE-001', '静音版 / 灰白', 99.00, 'active', NOW(), NOW()),
(1008, 'DIGI-MONITOR-001', '180Hz / IPS 屏', 1099.00, 'active', NOW(), NOW()),
(1009, 'DIGI-SPEAKER-001', '触屏版 / 浅灰', 259.00, 'active', NOW(), NOW()),
(1010, 'DIGI-CAMERA-001', '防水套装 / 标准版', 1299.00, 'active', NOW(), NOW()),
(2001, 'HOME-CUP-001', '500ml / 雾蓝', 89.00, 'active', NOW(), NOW()),
(2002, 'HOME-PILLOW-001', '标准版 / 灰色', 149.00, 'active', NOW(), NOW()),
(2003, 'HOME-BEDDING-001', '1.8m 床 / 雾灰', 329.00, 'active', NOW(), NOW()),
(2004, 'HOME-AROMA-001', '300ml / 原木色', 119.00, 'active', NOW(), NOW()),
(2005, 'HOME-FRYER-001', '5L / 智能款', 299.00, 'active', NOW(), NOW()),
(2006, 'HOME-RICE-001', '4L / 智能预约', 499.00, 'active', NOW(), NOW()),
(2007, 'HOME-DRYER-001', '1600W / 樱花粉', 269.00, 'active', NOW(), NOW()),
(2008, 'HOME-TOOTHBRUSH-001', '珍珠白 / 基础款', 199.00, 'active', NOW(), NOW()),
(2009, 'HOME-LAMP-001', '白色 / 无极调光', 159.00, 'active', NOW(), NOW()),
(2010, 'HOME-STORAGE-001', '66L / 米白', 59.00, 'active', NOW(), NOW()),
(3001, 'CLOTH-TSHIRT-001', '黑色 / L', 69.00, 'active', NOW(), NOW()),
(3002, 'CLOTH-HOODIE-001', '雾灰 / XL', 199.00, 'active', NOW(), NOW()),
(3003, 'CLOTH-DOWN-001', '米白 / M', 599.00, 'active', NOW(), NOW()),
(3004, 'CLOTH-JEANS-001', '深蓝 / 30', 229.00, 'active', NOW(), NOW()),
(3005, 'SPORT-SHOES-001', '黑色 / 42', 329.00, 'active', NOW(), NOW()),
(3006, 'CLOTH-CANVAS-001', '米白 / 39', 159.00, 'active', NOW(), NOW()),
(3007, 'CLOTH-BAG-001', '20L / 黑色', 249.00, 'active', NOW(), NOW()),
(4001, 'BEAUTY-CLEANSER-001', '120g / 温和型', 89.00, 'active', NOW(), NOW()),
(4002, 'BEAUTY-MASK-001', '10 片装', 69.00, 'active', NOW(), NOW()),
(4003, 'BEAUTY-CREAM-001', '50g / 滋润型', 199.00, 'active', NOW(), NOW()),
(4004, 'BEAUTY-PERFUME-001', '50ml', 359.00, 'active', NOW(), NOW()),
(5001, 'FOOD-NUTS-001', '30 袋装', 129.00, 'active', NOW(), NOW()),
(5002, 'FOOD-COFFEE-001', '20 包 / 中度烘焙', 79.00, 'active', NOW(), NOW()),
(5003, 'FOOD-MILK-001', '250ml × 24 盒', 89.00, 'active', NOW(), NOW()),
(5004, 'FOOD-PROTEIN-001', '香草味 / 1kg', 259.00, 'active', NOW(), NOW()),
(6001, 'BABY-DIAPER-001', 'L 码 / 48 片', 119.00, 'active', NOW(), NOW()),
(6002, 'BABY-WIPES-001', '80 抽 × 6 包', 49.00, 'active', NOW(), NOW()),
(7001, 'SPORT-YOGA-001', '183×61cm / 紫色', 99.00, 'active', NOW(), NOW()),
(7002, 'SPORT-MASSAGE-001', '便携款 / 灰色', 299.00, 'active', NOW(), NOW()),
(7003, 'SPORT-BADMINTON-001', '4U / 单拍', 269.00, 'active', NOW(), NOW()),
(7004, 'SPORT-JACKET-001', '男款 L / 黑色', 459.00, 'active', NOW(), NOW())
ON DUPLICATE KEY UPDATE
	product_id=VALUES(product_id), spec=VALUES(spec), price=VALUES(price),
	status=VALUES(status), updated_at=NOW();
