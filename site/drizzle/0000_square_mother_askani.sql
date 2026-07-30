CREATE TABLE `founding_access_submissions` (
	`id` integer PRIMARY KEY AUTOINCREMENT NOT NULL,
	`first_name` text NOT NULL,
	`email` text NOT NULL,
	`zip` text NOT NULL,
	`shopping_timeframe` text NOT NULL,
	`referral_source` text NOT NULL,
	`consent_accepted_at` text NOT NULL,
	`consent_version` text NOT NULL,
	`submitted_at` text NOT NULL
);
--> statement-breakpoint
CREATE INDEX `founding_access_submissions_email_idx` ON `founding_access_submissions` (`email`);