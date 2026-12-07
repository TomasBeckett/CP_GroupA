CREATE TABLE IF NOT EXISTS `screening_entities` (
  `screening_id` VARCHAR(64) NOT NULL PRIMARY KEY,
  `entity_name` VARCHAR(255) NOT NULL,
  `aliases_json` TEXT NOT NULL,
  `category` VARCHAR(16) NOT NULL,
  `source` VARCHAR(255),
  `reference_url` VARCHAR(1024),
  `created_by` VARCHAR(128),
  `created_at` TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  INDEX `idx_screening_category` (`category`),
  INDEX `idx_screening_name` (`entity_name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
