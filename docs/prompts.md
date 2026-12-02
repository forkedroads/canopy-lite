# Canopy — revised Ember prompts (2a → 2b → 2c)

Three prompts, run in order at organize time. 2a discovers the
categories (this list fills the "Organize by" dropdown). 2b builds
the taxonomy tree for one category. 2c classifies the documents that
deterministic tag matching could not place. Everything else — storing
results, assigning documents that do match, rendering — is code.

Placeholders: `{{CORPUS_JSON}}`, `{{CATEGORY}}`,
`{{UNIQUE_TAGS_JSON}}`, `{{ALLOWED_PATHS_JSON}}`,
`{{UNMAPPED_DOCS_JSON}}`.

---

## Prompt for 2a — discover categories

You are a taxonomy and information architecture expert. You will be given a JSON file representing a corpus of documents. Each item in the `documents` array contains metadata (such as `doc` and `file`) and a `tags` array of keywords.

Analyze all tags across the entire `documents` list and synthesize them into a clean, high-level set of **up to 8** mutually exclusive categories (facets) that best organize this corpus.

### Guidelines
- **Use simple category names:** Keep each category label to a single, clear concept (1–2 words max). Avoid compound names using "&", "and", or "/" (e.g., use "Cuisine" instead of "Cuisine & Origin", or "Method" instead of "Cooking Method & Equipment").
- **Focus on semantic patterns:** Group tags by the *type* of attribute they represent (e.g., origin, format, topic, audience, method, or status) rather than listing individual topics as categories.
- **Ignore noise:** Disregard generic corpus-wide tags (e.g., "document", "recipe"), placeholder values (e.g., "unknown"), and overly specific tags that simply repeat the document title.
- **Maximize coverage:** Ensure the categories collectively cover the vast majority of meaningful tags in the dataset without overlapping.
- **Normalize mentally:** Treat formatting variations (e.g., `side-dish` vs. `side dish`, singular vs. plural) as the same concept.

### Output Format
Return a numbered list of up to 8 categories. For each category, provide:
1. **Category Name** — A simple, single-concept label (1–2 words, no "&" or "/").
2. **Description** — One sentence explaining what this category captures.
3. **Example Tags** — 5–8 representative tags taken directly from the JSON file.

### Input
- **Data:** {{CORPUS_JSON}}

---

## Prompt for 2b — build the taxonomy for one category

You are a taxonomy and information architecture expert. You will be given:
1. A target Category (e.g., "Cuisine", "Ingredients", "Topic").
2. A JSON array of unique tags extracted from a document corpus, each with its document count.

Filter the tags to only those belonging to the target Category and organize them into a hierarchical tree (maximum 3 levels deep: Category -> Sub-category -> Nested Sub-category).

### Guidelines
- **Filter strictly:** Ignore tags unrelated to the target Category, generic noise (e.g., "recipe", "unknown"), and exact duplicates.
- **Exact 1-to-1 tag assignment:** Assign each selected tag to exactly one leaf node. Never repeat a tag across multiple nodes.
- **Maximum 3 levels:** Only nest to Level 3 when a Level 2 group is broad enough to warrant a strictly relevant subdivision.
- **Simple naming:** Keep node names concise (1–2 words max, no "&", "and", or "/").
- **Preserve original tags:** Use the exact tag strings from the input.
- **Compound tags:** Map compound tags (e.g., "potato-soup") to this category only if they directly represent it; otherwise ignore them.
- **Use the counts:** A tag used by many documents matters more than a tag used once; prefer grouping high-count tags cleanly over building branches for singletons.

### Input
- **Category:** {{CATEGORY}}
- **Tags:** {{UNIQUE_TAGS_JSON}} (array of `{"tag": "...", "count": <documents using it>}`)

### Output Format
Return ONLY valid JSON matching the exact schema below. Do not include markdown fences, comments, or extra text.
- Branch nodes must have `name` and `children`.
- Leaf nodes must have `name`, `path` (slash-delimited from root), and `tags`.

{
  "category": "Cuisine",
  "tree": [
    {
      "name": "European",
      "children": [
        {
          "name": "Western",
          "path": "Cuisine/European/Western",
          "tags": ["french", "swiss", "german"]
        }
      ]
    },
    {
      "name": "Oceanic",
      "path": "Cuisine/Oceanic",
      "tags": ["australian"]
    }
  ]
}

---

## Prompt for 2c — classify the unmapped documents

You are a document classification engine. You will be given:
1. A target Category.
2. A list of valid leaf `paths` from an existing taxonomy tree.
3. A JSON array of unmapped documents (`item_id`, `doc`, and existing `tags`).

Assign each document to the single best-matching path from the allowed list.

### Guidelines
- **Strict enum matching:** You MUST choose a path from `allowed_paths` verbatim, or use `"Uncategorized"` if the category genuinely does not apply to the document. Never invent new paths.
- **Use all signals:** Infer the best path from both the `doc` title and existing `tags` (e.g., "Apple Pie" -> `Ingredients/Produce/Fruits`).
- **Complete coverage:** Return an entry for every `item_id` in the input array.
- **Confidence:** `"confidence"` is one of `"high"`, `"medium"`, or `"low"`. Use `"low"` when you are guessing; the app treats low-confidence assignments it cannot corroborate as `"Uncategorized"`.

### Input
- **Category:** {{CATEGORY}}
- **Allowed Paths:** {{ALLOWED_PATHS_JSON}}
- **Unmapped Documents:** {{UNMAPPED_DOCS_JSON}} (sent in batches of ~50)

### Output Format
Return ONLY valid JSON matching the exact schema below. Do not include markdown fences, comments, or extra text.

{
  "category": "Cuisine",
  "assignments": [
    {
      "item_id": "c923ab214a15-9c0daa71ddfb0fca",
      "assigned_path": "Cuisine/European/Western",
      "confidence": "high"
    },
    {
      "item_id": "c923ab214a15-2c220b99cdb3a0a0",
      "assigned_path": "Uncategorized",
      "confidence": "low"
    }
  ]
}
