-- Skintelligent MySQL schema
-- Creates the database and all tables required by the current FastAPI backend.
-- Target: MySQL 8.x / InnoDB / utf8mb4

SET NAMES utf8mb4;
SET time_zone = '+00:00';

CREATE DATABASE IF NOT EXISTS `skintelligent`
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE `skintelligent`;

CREATE TABLE IF NOT EXISTS `users` (
  `user_id` INT NOT NULL AUTO_INCREMENT,
  `name` VARCHAR(100) NOT NULL,
  `email` VARCHAR(255) NOT NULL,
  `password_hash` VARCHAR(255) NOT NULL,
  `age_range` VARCHAR(50) NULL,
  `gender` VARCHAR(50) NULL,
  `birth_year` SMALLINT NULL,
  `created_at` DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  `updated_at` DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`user_id`),
  UNIQUE KEY `uq_users_email` (`email`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `user_skin_profile` (
  `profile_id` INT NOT NULL AUTO_INCREMENT,
  `user_id` INT NOT NULL,
  `skin_type` VARCHAR(32) NOT NULL,
  `skin_tone` VARCHAR(100) NULL,
  `skin_concerns` JSON NOT NULL,
  `skin_sensitivity` VARCHAR(32) NOT NULL DEFAULT 'medium',
  `eye_color` VARCHAR(50) NULL,
  `hair_color` VARCHAR(50) NULL,
  `acne_prone` TINYINT(1) NOT NULL DEFAULT 0,
  `fragrance_allergy` TINYINT(1) NOT NULL DEFAULT 0,
  `ingredient_preferences` JSON NOT NULL,
  `ingredient_avoid` JSON NOT NULL,
  `preferred_product_types` JSON NOT NULL,
  `budget_range` VARCHAR(32) NOT NULL DEFAULT 'mid',
  `routine_level` VARCHAR(32) NOT NULL DEFAULT 'basic',
  PRIMARY KEY (`profile_id`),
  UNIQUE KEY `uq_user_skin_profile_user_id` (`user_id`),
  CONSTRAINT `fk_user_skin_profile_user_id`
    FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`)
    ON DELETE CASCADE
    ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `ingredients` (
  `ingredient_id` INT NOT NULL AUTO_INCREMENT,
  `name` VARCHAR(120) NOT NULL,
  `benefits` JSON NOT NULL,
  `caution_flags` JSON NOT NULL,
  PRIMARY KEY (`ingredient_id`),
  UNIQUE KEY `uq_ingredients_name` (`name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `products` (
  `product_id` INT NOT NULL AUTO_INCREMENT,
  `sephora_product_id` VARCHAR(32) NULL,
  `product_name` VARCHAR(255) NOT NULL,
  `brand` VARCHAR(120) NOT NULL,
  `category` VARCHAR(64) NOT NULL,
  `price` DOUBLE NOT NULL,
  `description` TEXT NOT NULL,
  `skin_types` JSON NOT NULL,
  `skin_concerns` JSON NOT NULL,
  `ingredients` JSON NOT NULL,
  `free_from` JSON NOT NULL,
  `tags` JSON NOT NULL,
  `irritation_risk` DOUBLE NOT NULL,
  `popularity_score` DOUBLE NOT NULL,
  `worth_the_hype_score` DOUBLE NOT NULL,
  `worth_the_hype_label` VARCHAR(64) NOT NULL,
  `review_sentiment_by_skin_type` JSON NOT NULL,
  `concern_sentiment` JSON NOT NULL,
  PRIMARY KEY (`product_id`),
  UNIQUE KEY `uq_products_sephora_product_id` (`sephora_product_id`),
  KEY `ix_products_product_name` (`product_name`),
  KEY `ix_products_brand` (`brand`),
  KEY `ix_products_category` (`category`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `saved_products` (
  `saved_id` INT NOT NULL AUTO_INCREMENT,
  `user_id` INT NOT NULL,
  `product_id` INT NOT NULL,
  `saved_date` DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`saved_id`),
  UNIQUE KEY `uq_saved_user_product` (`user_id`, `product_id`),
  KEY `ix_saved_products_user_id` (`user_id`),
  KEY `ix_saved_products_product_id` (`product_id`),
  KEY `ix_saved_products_saved_date` (`saved_date`),
  CONSTRAINT `fk_saved_products_user_id`
    FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`)
    ON DELETE CASCADE
    ON UPDATE CASCADE,
  CONSTRAINT `fk_saved_products_product_id`
    FOREIGN KEY (`product_id`) REFERENCES `products` (`product_id`)
    ON DELETE CASCADE
    ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `recommendation_history` (
  `rec_id` INT NOT NULL AUTO_INCREMENT,
  `user_id` INT NOT NULL,
  `product_id` INT NOT NULL,
  `recommendation_score` DOUBLE NOT NULL,
  `reason_codes` JSON NOT NULL,
  `warnings` JSON NOT NULL,
  `score_breakdown` JSON NOT NULL,
  `date_recommended` DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`rec_id`),
  KEY `ix_recommendation_history_user_id` (`user_id`),
  KEY `ix_recommendation_history_product_id` (`product_id`),
  KEY `ix_recommendation_history_date_recommended` (`date_recommended`),
  KEY `ix_recommendation_history_user_date_score` (`user_id`, `date_recommended`, `recommendation_score`),
  CONSTRAINT `fk_recommendation_history_user_id`
    FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`)
    ON DELETE CASCADE
    ON UPDATE CASCADE,
  CONSTRAINT `fk_recommendation_history_product_id`
    FOREIGN KEY (`product_id`) REFERENCES `products` (`product_id`)
    ON DELETE CASCADE
    ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `auth_sessions` (
  `session_id` INT NOT NULL AUTO_INCREMENT,
  `user_id` INT NOT NULL,
  `token_hash` VARCHAR(64) NOT NULL,
  `created_at` DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  `expires_at` DATETIME(6) NOT NULL,
  `last_seen_at` DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`session_id`),
  UNIQUE KEY `uq_auth_sessions_token_hash` (`token_hash`),
  KEY `ix_auth_sessions_user_id` (`user_id`),
  KEY `ix_auth_sessions_expires_at` (`expires_at`),
  CONSTRAINT `fk_auth_sessions_user_id`
    FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`)
    ON DELETE CASCADE
    ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `auth_rate_limits` (
  `rate_limit_id` INT NOT NULL AUTO_INCREMENT,
  `action` VARCHAR(32) NOT NULL,
  `identifier` VARCHAR(255) NOT NULL,
  `source_ip` VARCHAR(64) NOT NULL,
  `failure_count` INT NOT NULL DEFAULT 0,
  `window_started_at` DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  `last_failed_at` DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  `blocked_until` DATETIME(6) NULL,
  PRIMARY KEY (`rate_limit_id`),
  UNIQUE KEY `uq_auth_rate_limit_scope` (`action`, `identifier`, `source_ip`),
  KEY `ix_auth_rate_limits_action` (`action`),
  KEY `ix_auth_rate_limits_identifier` (`identifier`),
  KEY `ix_auth_rate_limits_source_ip` (`source_ip`),
  KEY `ix_auth_rate_limits_blocked_until` (`blocked_until`),
  KEY `ix_auth_rate_limits_last_failed_at` (`last_failed_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `product_ingredients` (
  `id` INT NOT NULL AUTO_INCREMENT,
  `product_id` INT NOT NULL,
  `ingredient_id` INT NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_product_ingredient` (`product_id`, `ingredient_id`),
  KEY `ix_product_ingredients_product_id` (`product_id`),
  KEY `ix_product_ingredients_ingredient_id` (`ingredient_id`),
  CONSTRAINT `fk_product_ingredients_product_id`
    FOREIGN KEY (`product_id`) REFERENCES `products` (`product_id`)
    ON DELETE CASCADE
    ON UPDATE CASCADE,
  CONSTRAINT `fk_product_ingredients_ingredient_id`
    FOREIGN KEY (`ingredient_id`) REFERENCES `ingredients` (`ingredient_id`)
    ON DELETE CASCADE
    ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `reviews` (
  `review_id` INT NOT NULL AUTO_INCREMENT,
  `product_id` INT NOT NULL,
  `author_id` VARCHAR(64) NOT NULL,
  `rating` INT NOT NULL,
  `is_recommended` TINYINT(1) NULL,
  `helpfulness` DOUBLE NULL,
  `total_feedback_count` INT NOT NULL DEFAULT 0,
  `total_neg_feedback_count` INT NOT NULL DEFAULT 0,
  `total_pos_feedback_count` INT NOT NULL DEFAULT 0,
  `submission_time` DATETIME(6) NULL,
  `review_text` TEXT NULL,
  `review_title` VARCHAR(255) NULL,
  `skin_tone` VARCHAR(64) NULL,
  `eye_color` VARCHAR(64) NULL,
  `skin_type` VARCHAR(64) NULL,
  `hair_color` VARCHAR(64) NULL,
  PRIMARY KEY (`review_id`),
  KEY `ix_reviews_product_id` (`product_id`),
  KEY `ix_reviews_author_id` (`author_id`),
  KEY `ix_reviews_skin_type` (`skin_type`),
  KEY `ix_reviews_product_skin_type` (`product_id`, `skin_type`),
  CONSTRAINT `fk_reviews_product_id`
    FOREIGN KEY (`product_id`) REFERENCES `products` (`product_id`)
    ON DELETE CASCADE
    ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
