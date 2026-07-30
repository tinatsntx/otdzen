import { defineCollection, z } from "astro:content";
import { glob } from "astro/loaders";

const articles = defineCollection({
  loader: glob({ pattern: "**/*.md", base: "./src/content/articles" }),
  schema: z.object({
    title: z.string(),
    meta_title: z.string(),
    meta_description: z.string(),
    slug: z.string(),
    tags: z.array(z.string()),
    category: z.string(),
    intent: z.string(),
    status: z.string(),
    date_published: z.coerce.date(),
    date_modified: z.coerce.date(),
    author_name: z.string(),
    reviewed_by: z.string(),
    quick_answer: z.string(),
  }),
});

export const collections = { articles };
