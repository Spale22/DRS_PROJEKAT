-- MySQL 8.4 schema reference for Alembic revision catalog_integrity.
-- Derived from the migrations for documentation. Apply Alembic to initialize or upgrade.

SET @saved_foreign_key_checks = @@FOREIGN_KEY_CHECKS;
SET FOREIGN_KEY_CHECKS = 0;

CREATE TABLE `catch_images` (
  `owner_id` bigint unsigned NOT NULL,
  `content` mediumblob NOT NULL,
  `mime_type` varchar(64) NOT NULL,
  `size_bytes` int NOT NULL,
  `width` int NOT NULL,
  `height` int NOT NULL,
  PRIMARY KEY (`owner_id`),
  CONSTRAINT `fk_catch_images_owner` FOREIGN KEY (`owner_id`) REFERENCES `catches` (`id`) ON DELETE CASCADE,
  CONSTRAINT `ck_catch_images_size` CHECK (`size_bytes` BETWEEN 1 AND 5242880),
  CONSTRAINT `ck_catch_images_dimensions` CHECK (`width` > 0 AND `height` > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `catches` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `user_id` bigint unsigned DEFAULT NULL,
  `location_id` bigint unsigned NOT NULL,
  `species_id` bigint unsigned NOT NULL,
  `weight_kg` decimal(8,3) NOT NULL,
  `length_cm` decimal(7,2) NOT NULL,
  `caught_on` date NOT NULL,
  `created_at` datetime NOT NULL DEFAULT (now()),
  `updated_at` datetime NOT NULL DEFAULT (now()),
  PRIMARY KEY (`id`),
  KEY `ix_catches_location_weight_id` (`location_id`,`weight_kg`,`id`),
  KEY `ix_catches_user_caught_on` (`user_id`,`caught_on`),
  KEY `ix_catches_species_id` (`species_id`),
  CONSTRAINT `fk_catches_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE SET NULL,
  CONSTRAINT `fk_catches_location` FOREIGN KEY (`location_id`) REFERENCES `locations` (`id`) ON DELETE CASCADE,
  CONSTRAINT `fk_catches_species` FOREIGN KEY (`species_id`) REFERENCES `fish_species` (`id`) ON DELETE RESTRICT,
  CONSTRAINT `ck_catches_weight` CHECK (`weight_kg` > 0),
  CONSTRAINT `ck_catches_length` CHECK (`length_cm` > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `comment_images` (
  `owner_id` bigint unsigned NOT NULL,
  `content` mediumblob NOT NULL,
  `mime_type` varchar(64) NOT NULL,
  `size_bytes` int unsigned NOT NULL,
  `width` int unsigned NOT NULL,
  `height` int unsigned NOT NULL,
  PRIMARY KEY (`owner_id`),
  CONSTRAINT `fk_comment_images_owner` FOREIGN KEY (`owner_id`) REFERENCES `comments` (`id`) ON DELETE CASCADE,
  CONSTRAINT `ck_comment_images_mime_type` CHECK (`mime_type` IN ('image/jpeg','image/png','image/webp')),
  CONSTRAINT `ck_comment_images_size_bytes` CHECK (`size_bytes` BETWEEN 1 AND 5242880),
  CONSTRAINT `ck_comment_images_width` CHECK (`width` BETWEEN 1 AND 4096),
  CONSTRAINT `ck_comment_images_height` CHECK (`height` BETWEEN 1 AND 4096)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `comments` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `location_id` bigint unsigned NOT NULL,
  `user_id` bigint unsigned DEFAULT NULL,
  `title` varchar(150) NOT NULL,
  `body` text NOT NULL,
  `created_at` datetime NOT NULL DEFAULT (now()),
  PRIMARY KEY (`id`),
  KEY `ix_comments_location_created_id` (`location_id`,`created_at`,`id`),
  KEY `ix_comments_user_id` (`user_id`),
  CONSTRAINT `fk_comments_location_id_locations` FOREIGN KEY (`location_id`) REFERENCES `locations` (`id`) ON DELETE CASCADE,
  CONSTRAINT `ck_comments_body` CHECK ((char_length(`body`) <= 5000)),
  CONSTRAINT `ck_comments_title` CHECK ((char_length(`title`) <= 150)),
  CONSTRAINT `fk_comments_user_id_users` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `favorites` (
  `user_id` bigint unsigned NOT NULL,
  `location_id` bigint unsigned NOT NULL,
  `created_at` datetime NOT NULL DEFAULT (now()),
  PRIMARY KEY (`user_id`,`location_id`),
  KEY `ix_favorites_location_id` (`location_id`),
  CONSTRAINT `fk_favorites_location_id_locations` FOREIGN KEY (`location_id`) REFERENCES `locations` (`id`) ON DELETE CASCADE,
  CONSTRAINT `fk_favorites_user_id_users` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `fish_species` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `name` varchar(100) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_fish_species_name` (`name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `follows` (
  `user_id` bigint unsigned NOT NULL,
  `location_id` bigint unsigned NOT NULL,
  `created_at` datetime NOT NULL DEFAULT (now()),
  PRIMARY KEY (`user_id`,`location_id`),
  KEY `ix_follows_location_id` (`location_id`),
  CONSTRAINT `fk_follows_user_id_users` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE,
  CONSTRAINT `fk_follows_location_id_locations` FOREIGN KEY (`location_id`) REFERENCES `locations` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `location_images` (
  `owner_id` bigint unsigned NOT NULL,
  `content` mediumblob NOT NULL,
  `mime_type` varchar(64) NOT NULL,
  `size_bytes` int unsigned NOT NULL,
  `width` int unsigned NOT NULL,
  `height` int unsigned NOT NULL,
  PRIMARY KEY (`owner_id`),
  CONSTRAINT `fk_location_images_owner` FOREIGN KEY (`owner_id`) REFERENCES `locations` (`id`) ON DELETE CASCADE,
  CONSTRAINT `ck_location_images_mime_type` CHECK (`mime_type` IN ('image/jpeg','image/png','image/webp')),
  CONSTRAINT `ck_location_images_size_bytes` CHECK (`size_bytes` BETWEEN 1 AND 5242880),
  CONSTRAINT `ck_location_images_width` CHECK (`width` BETWEEN 1 AND 4096),
  CONSTRAINT `ck_location_images_height` CHECK (`height` BETWEEN 1 AND 4096)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `location_tags` (
  `location_id` bigint unsigned NOT NULL,
  `tag_id` bigint unsigned NOT NULL,
  PRIMARY KEY (`location_id`,`tag_id`),
  KEY `tag_id` (`tag_id`),
  CONSTRAINT `fk_location_tags_location_id_locations` FOREIGN KEY (`location_id`) REFERENCES `locations` (`id`) ON DELETE CASCADE,
  CONSTRAINT `fk_location_tags_tag_id_tags` FOREIGN KEY (`tag_id`) REFERENCES `tags` (`id`) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `location_target_species` (
  `location_id` bigint unsigned NOT NULL,
  `species_id` bigint unsigned NOT NULL,
  PRIMARY KEY (`location_id`,`species_id`),
  KEY `species_id` (`species_id`),
  CONSTRAINT `fk_location_target_species_location_id_locations` FOREIGN KEY (`location_id`) REFERENCES `locations` (`id`) ON DELETE CASCADE,
  CONSTRAINT `fk_location_target_species_species_id_fish_species` FOREIGN KEY (`species_id`) REFERENCES `fish_species` (`id`) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `locations` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `author_id` bigint unsigned DEFAULT NULL,
  `name` varchar(150) NOT NULL,
  `latitude` decimal(9,6) NOT NULL,
  `longitude` decimal(9,6) NOT NULL,
  `water_type` varchar(50) NOT NULL,
  `recommended_season` varchar(100) NOT NULL,
  `recommended_time_of_day` varchar(100) NOT NULL,
  `duration_minutes` int NOT NULL,
  `difficulty` varchar(20) NOT NULL,
  `recommended_fisher_count` int NOT NULL,
  `equipment_bait` text NOT NULL,
  `technique_steps` text NOT NULL,
  `weather_revision` int NOT NULL DEFAULT '1',
  `created_at` datetime NOT NULL DEFAULT (now()),
  `updated_at` datetime NOT NULL DEFAULT (now()),
  PRIMARY KEY (`id`),
  KEY `ix_locations_author_id` (`author_id`),
  KEY `ix_locations_water_type` (`water_type`),
  CONSTRAINT `ck_locations_difficulty` CHECK ((`difficulty` in (_utf8mb4'beginner',_utf8mb4'intermediate',_utf8mb4'advanced'))),
  CONSTRAINT `ck_locations_duration` CHECK ((`duration_minutes` > 0)),
  CONSTRAINT `ck_locations_fisher_count` CHECK ((`recommended_fisher_count` > 0)),
  CONSTRAINT `ck_locations_latitude` CHECK ((`latitude` between -(90) and 90)),
  CONSTRAINT `ck_locations_longitude` CHECK ((`longitude` between -(180) and 180)),
  CONSTRAINT `fk_locations_author_id_users` FOREIGN KEY (`author_id`) REFERENCES `users` (`id`) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `ratings` (
  `location_id` bigint unsigned NOT NULL,
  `user_id` bigint unsigned NOT NULL,
  `value` int NOT NULL,
  `created_at` datetime NOT NULL DEFAULT (now()),
  `updated_at` datetime NOT NULL DEFAULT (now()),
  PRIMARY KEY (`location_id`,`user_id`),
  KEY `ix_ratings_location_id` (`location_id`),
  CONSTRAINT `fk_ratings_location_id_locations` FOREIGN KEY (`location_id`) REFERENCES `locations` (`id`) ON DELETE CASCADE,
  KEY `fk_ratings_user_id_users` (`user_id`),
  CONSTRAINT `ck_ratings_value` CHECK ((`value` between 1 and 5)),
  CONSTRAINT `fk_ratings_user_id_users` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `role_requests` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `user_id` bigint unsigned NOT NULL,
  `status` varchar(16) NOT NULL DEFAULT 'pending',
  `rejection_reason` varchar(1000) DEFAULT NULL,
  `decided_by` bigint unsigned DEFAULT NULL,
  `decided_at` datetime DEFAULT NULL,
  `created_at` datetime NOT NULL DEFAULT (now()),
  PRIMARY KEY (`id`),
  KEY `ix_role_requests_status_created_at` (`status`,`created_at`),
  KEY `ix_role_requests_user_id_status` (`user_id`,`status`),
  KEY `fk_role_requests_decided_by_users` (`decided_by`),
  CONSTRAINT `fk_role_requests_user_id_users` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE,
  CONSTRAINT `fk_role_requests_decided_by_users` FOREIGN KEY (`decided_by`) REFERENCES `users` (`id`) ON DELETE SET NULL,
  CONSTRAINT `ck_role_requests_status` CHECK (`status` IN ('pending','approved','rejected')),
  CONSTRAINT `ck_role_requests_reason` CHECK ((`status` = 'rejected' AND `rejection_reason` IS NOT NULL AND CHAR_LENGTH(TRIM(`rejection_reason`)) > 0) OR (`status` <> 'rejected' AND `rejection_reason` IS NULL)),
  CONSTRAINT `ck_role_requests_decision` CHECK ((`status` = 'pending' AND `decided_at` IS NULL) OR (`status` <> 'pending' AND `decided_at` IS NOT NULL))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `tags` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `code` varchar(50) NOT NULL,
  `name` varchar(100) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_tags_code` (`code`),
  UNIQUE KEY `uq_tags_name` (`name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `user_images` (
  `owner_id` bigint unsigned NOT NULL,
  `content` mediumblob NOT NULL,
  `mime_type` varchar(64) NOT NULL,
  `size_bytes` int unsigned NOT NULL,
  `width` int unsigned NOT NULL,
  `height` int unsigned NOT NULL,
  PRIMARY KEY (`owner_id`),
  CONSTRAINT `fk_user_images_owner_id_users` FOREIGN KEY (`owner_id`) REFERENCES `users` (`id`) ON DELETE CASCADE,
  CONSTRAINT `ck_user_images_mime_type` CHECK (`mime_type` IN ('image/jpeg','image/png','image/webp')),
  CONSTRAINT `ck_user_images_size_bytes` CHECK (`size_bytes` BETWEEN 1 AND 5242880),
  CONSTRAINT `ck_user_images_width` CHECK (`width` BETWEEN 1 AND 4096),
  CONSTRAINT `ck_user_images_height` CHECK (`height` BETWEEN 1 AND 4096)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `users` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `first_name` varchar(100) NOT NULL,
  `last_name` varchar(100) NOT NULL,
  `email` varchar(254) NOT NULL,
  `password_hash` varchar(512) NOT NULL,
  `auth_version` int unsigned NOT NULL DEFAULT '1',
  `birth_date` date NOT NULL,
  `gender` varchar(32) NOT NULL,
  `country` varchar(100) NOT NULL,
  `street` varchar(150) NOT NULL,
  `street_number` varchar(20) NOT NULL,
  `role` varchar(16) NOT NULL DEFAULT 'fisher',
  `created_at` datetime NOT NULL DEFAULT (now()),
  `updated_at` datetime NOT NULL DEFAULT (now()),
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_users_email` (`email`),
  KEY `ix_users_role` (`role`),
  CONSTRAINT `ck_users_auth_version` CHECK ((`auth_version` >= 1)),
  CONSTRAINT `ck_users_role` CHECK ((`role` in (_utf8mb4'fisher',_utf8mb4'author',_utf8mb4'admin')))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

SET FOREIGN_KEY_CHECKS = @saved_foreign_key_checks;
