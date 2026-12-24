# Single-word retrieval audit (ODF 1.0.4)

The installed 100-paper index was copied to a temporary directory for read-only
experiments. The application was stopped while copying. The source app searched
that copy with `top_k=10` and file grouping, before and after the short-query
guardrail. The live index and user files were not reset.

| Query | Before | After | First result after change |
|---|---:|---:|---|
| `njgjhvh` | 0 | 0 | — |
| `asdfghjkl` | 0 | 0 | — |
| `zqxv flibberwump` | 0 | 0 | — |
| `ai` | 10 | 1 | *Building AI Agents for Nonstationary Environments in Finance and Beyond* |
| `checkpoint` | 10 | 1 | *Nested-MoE: Learning a Model Family Across Memory Budgets from One Pretrained MoE* |
| `brain` | 9 | 1 | *Probing the Representational Structure of Food and Social Craving in the Human Brain* |
| `biology` | 10 | 3 | *Fractals and mirrors in evolutionary kaleidoscopes* |
| `climate` | 7 | 1 | A paper on canopy structure |
| `document` | 7 | 2 | Two indexed `requirements.txt` files |

The known mixture-of-experts question still returned its intended paper alone.
The saved evaluation retained the known paper for all 55 test paraphrases and
rejected all 15 test negatives. These are exploratory checks on a corpus used
to shape the rules; they do not establish precision on unseen collections.
Broad words can still have multiple plausible meanings. Similarity percentages
are cosine scores, not calibrated probabilities of relevance.
