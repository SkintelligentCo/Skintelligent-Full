USE `skintelligent`;

ALTER TABLE `users`
  ADD COLUMN IF NOT EXISTS `birth_year` SMALLINT NULL AFTER `gender`;
