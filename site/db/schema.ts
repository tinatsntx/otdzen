import { index, integer, sqliteTable, text } from "drizzle-orm/sqlite-core";

export const foundingAccessSubmissions = sqliteTable(
  "founding_access_submissions",
  {
    id: integer("id").primaryKey({ autoIncrement: true }),
    firstName: text("first_name").notNull(),
    email: text("email").notNull(),
    zip: text("zip").notNull(),
    shoppingTimeframe: text("shopping_timeframe").notNull(),
    referralSource: text("referral_source").notNull(),
    consentAcceptedAt: text("consent_accepted_at").notNull(),
    consentVersion: text("consent_version").notNull(),
    submittedAt: text("submitted_at").notNull(),
  },
  (table) => [
    index("founding_access_submissions_email_idx").on(table.email),
  ],
);
