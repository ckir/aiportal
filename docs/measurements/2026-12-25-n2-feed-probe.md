# Candidate news feeds: do they fetch, and do their pages yield text (plan N2)

Probed on 2026-12-25 at about 07:10Z with a scratch script: one GET per feed, then
`aiportal.fetch.fetch_page` and `extract_text` on up to five of its newest items. No model was
called. One sample; feeds and pages change daily. "Enough" is the S0 minimum of 3,000
characters of extracted text. The newsroom has no feed fetcher yet, so the feeds themselves
were read with the standard library, not with the project's fetcher.

| Feed | Format | Items | In the last 7 days | Extracted characters of the newest pages | Enough |
|---|---|---|---|---|---|
| `https://openai.com/news/rss.xml` | RSS | 1,492 | 13 | 5,954; too large; 8,144; 12,865; 2,903 | 3 of 5 |
| `https://huggingface.co/blog/feed.xml` | RSS | 100 | 2 | 5,562; 9,970 | 2 of 2 |
| `https://blog.google/technology/ai/rss/` | RSS | 20 | 2 | 28,310; 7,340 | 2 of 2 |
| `https://research.google/blog/rss/` | RSS | 100 | 5 | 9,261; 8,002; 11,700; 3,454; 10,887 | 5 of 5 |
| `https://mistral.ai/rss.xml` | RSS | 101 | 1 | 10,325 | 1 of 1 |
| `https://blogs.nvidia.com/feed/` | RSS | 18 | 0 | 27,454; 4,526; 2,506; 4,615; 6,697 | 4 of 5 |
| `https://www.microsoft.com/en-us/research/feed/` | RSS | 10 | 0 | 10,989; 12,382; 8,354; timeout; timeout | 3 of 5 |
| `https://aws.amazon.com/blogs/machine-learning/feed/` | RSS | 20 | 20 | 14,676; 13,564; 8,924; 8,603; 9,229 | 5 of 5 |
| `https://www.technologyreview.com/topic/artificial-intelligence/feed` | RSS | 10 | 5 | 16,532; 4,672; 21,344; 16,784; 7,658 | 5 of 5 |
| `https://techcrunch.com/category/artificial-intelligence/feed/` | RSS | 20 | 20 | 7,337; 7,208; 3,122; 2,333; 5,740 | 4 of 5 |
| `https://the-decoder.com/feed/` | RSS | 10 | 10 | 7,722; 1,382; 2,546; 3,149; 7,415 | 3 of 5 |
| `https://arstechnica.com/ai/feed/` | RSS | 20 | 12 | 3,105; 5,030; 1,644; 5,292; 2,769 | 3 of 5 |
| `https://rss.arxiv.org/rss/cs.AI` | RSS | 401 | 401 | 457 each (the abstract is not in a paragraph) | 0 of 5 |
| `https://simonwillison.net/atom/everything/` | Atom | 30 | 21 | 300 to 851 | 0 of 5 |
| `https://deepmind.google/blog/rss.xml` | - | - | - | the answer was not XML | - |
| `https://ai.meta.com/blog/rss/` | - | - | - | the XML was not well formed | - |
| `https://www.anthropic.com/rss.xml`, `/news/rss.xml` | - | - | - | 404 | - |

- Every feed that parsed links only to its own host. None carried a DOCTYPE or an entity
  declaration.
- Feed summaries are short (15 to 1,100 characters); the page text is needed, as the design says.
- The week probed includes a holiday, so "in the last 7 days" is low for the makers' blogs.
- Not measured: two feeds reporting one event, how the counts move over a month, and the feeds
  that failed (no second address was tried).
