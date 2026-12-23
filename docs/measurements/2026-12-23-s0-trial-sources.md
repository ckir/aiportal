# S0 trial 20261223T035037Z: material handed to the models

## Source 1

- URL: https://huggingface.co/blog/tokenizers-v1-release
- Characters: 11778

```
This post looks best in dark mode: switch the theme at the bottom of the page.

Three months after the first release candidate, we're excited to announce we have released version 1.0.0 of the tokenizers library: up to 50× faster than 0.23, with the same token ids in 99.99% of encodes.

Our pledge: making huggingface tokenizers the open reference for tokenization, fast enough for production and most flexible for research. We are committed to pushing the boundaries of performance for both inference and training of tokenizers.

This release is the materialization of a year of innovation and improvement in the tokenization ecosystem, done in the open alongside the projects that empowered the field.

Get started in Python, Rust or JavaScript. Upgrading from 0.x? See the migration guide.

2026 has seen an epic push towards making open-source tokenizers fast and efficient. Inspired by each other, the whole ecosystem got better and faster.

Figure 1: Single-thread encode throughput of each library's releases, by release date. Code and command, results.

With the v1.0.0 release, huggingface tokenizers got up to 50x faster than the previous stable release (0.23). Dive into the details at the end of this post.

We drew inspiration from others' work:

fastokens and tokie in turn build on code and ideas from tokenizers (1, 2).

This is how open source moves the whole field forward.

tokenizers was first released in December 2019, already 7 years ago! Since then, maintainers took extra care to preserve behavior from version to version, effectively making tokenizers the reference for how a given text is tokenized.

We took the opportunity of the v1 release to ship some pragmatic modernization, which changes ids in a few deliberate places: newer Unicode tables, and matching 0.22 where 0.23 had regressed. To make sure upgrading to v1 does not silently degrade your model's quality, we ran a thorough parity survey against 0.23.

We took every distinct tokenizer among the 50,000 most downloaded models on the Hub (3,611 tokenizers, 1.4 billion monthly downloads) and compared v1 against 0.23.3:

Figure 2: Share of encodes where tokenizers v1 gives the same ids as 0.23.3. Code, results.

v1 gives exactly the same ids as 0.23 in 99.99% of encodes (one encode is one document through one tokenizer), on FineWeb and on the conversations alike.

The differences are concentrated in rare scripts only on BERT-style tokenizers: Newa, Cree and Canadian Syllabics, Telugu, Tamil, Balinese, Thai, Kannada, Linear A, Braille, Myanmar and Hebrew. They come from punctuation and Unicode tables which were updated in v1, and are tracked in #2728, #2729 and #2730.

The data and code to reproduce this are in the appendix.

tokenizers should run everywhere your model does. v1 includes WebAssembly bindings and reduces the library size and memory use, to make it easier to run tokenizers in the browser and on edge devices.

The demo below runs entirely in your browser, with tokenizers compiled to WebAssembly. Give it a spin with any tokenizer from the Hub and your own text!

Beyond this demo, tokenizers ships precompiled for every major target:

On phones and edge devices, every megabyte counts. v1 lets each use case build only the features it needs, and stores its vocabulary in a compact perfect-hash table:

We take extra care about making tokenizers faster on all Unicode scripts, covering most of humanity's written languages.

Figure 3: Single-thread encode speedup of tokenizers 1.0 over 0.23. Code and command, results.

This release is only a beginning. Here's what you should expect next:

Come and contribute to pushing the open frontier further on GitHub!

This project would not be what it is without the community. Many thanks to all the contributors.

Special mention to the other open-source tokenization projects we learned from: gigatoken, fastokens, tokie, tiktoken and tiktoken-rs, kitoken, wordchipper, ai-tokenizer and GitHub's rust-gems.

Open-source is not a zero-sum game!

Building on the shoulders of giants: PtrHash for perfect hashing, Parabix and the MICRO'25 interleaved bitstream paper for SIMD parsing.

In this section, we give more details about the optimizations behind the up to 50× speedup of tokenizers v1:

Here is how they stack up, from the input text to the token ids:

Figure 4: How the optimizations stack up. Each box is explained in one of the sections below.

Most tokenizers have a step called "pre-tokenization", where the input text is split into smaller words, easier and faster to process with tokenization algorithms. Pre-tokenization is traditionally expressed as a regular expression, or "regex": a small language for describing text patterns. Regexes are easy to write and very flexible, which gives model authors a lot of freedom in how they pre-tokenize text.

However, the programs that run these patterns, called "regex engines", are slow. They have to support everything the regex language can express, even when a pattern only uses a small part of it.

Most LLM tokenizers build on each other and reuse each other's pre-tokenization regex, meaning that generality is not needed in practice in tokenizers.

We replaced the regex engine with custom-made, SIMD splitters for the main families of tokenizers regex: the splitters cover the patterns of GPT-2, the Llama 3 family (cl100k), gpt-oss (o200k), Mistral's Tekken and Kimi K2.

While a regex engine reads the text one character at a time updating its state at each step, our pre-tokenizer, bitcannon, works on 64 bytes at a time instead:

The approach builds on Parabix, which parses text with bitstreams, and on the MICRO'25 paper on interleaved bitstream execution, which fuses all of a pattern's operations into one loop over the input instead of one pass per operation.

Figure 5 (animated): bitcannon splitting a line of text into pre-tokens.

To match \p{L} pattern (any letter) or \p{N} pattern (any number), a regex engine needs to know the Unicode class of every possible character. In v0.23, that knowledge came from the Oniguruma C library, plus unicode-categories, regex-syntax and regex-automata. Oniguruma also meant compiling C on every platform we ship to.

bitcannon has zero runtime dependencies:

Overall, the size of the pre-tokenization code in the compiled binary was reduced by a factor 13.

Figure 6: Binary size of the pre-tokenization component in the compiled library, v0.23.1 vs v1

PRs: #2150 (SIMD UTF-8 classifier + bitmap_gen, drops onig) · #2257, #2263, #2567 (Tekken, literals, Kimi K2) · #2434, #2650 (bitcannon + RVV SIMD) · #2472 (drop unicode-normalization-alignments) · #2558 (Unicode 16 parity tables).

Tokenizers v1 stores the tokenizers' vocabulary in perfect hash tables.

A regular hash table has to deal with collisions: two keys land on the same slot, so the table keeps chains or probes the neighbours, and a lookup may touch several places in memory. A perfect hash function avoids this by being built for one fixed set of keys. Every key of the set gets its own slot, by construction. A lookup is: hash the key, compute the slot, read it. A minimal perfect hash goes further and uses no more slots than keys.

It fits the nature of vocabulary (finite, known in advance set of keys) and has nice properties for performance (local, compact).

Local: the lookup reads one 16-byte entry, a 64-bit key and the token id, instead of following pointers. Compact: for GPT-2 the index that finds the slot of a token takes 16 KB for 50,257 tokens, about 2.6 bits per token. We use PtrHash (paper) to build it. Our tables keep about 1% of empty slots, which makes lookups cheaper.

One catch: a perfect hash only promises anything for the keys it was built on. A word that is not in the vocabulary still lands on some slot. So the entry stores the full key, and a lookup ends with one comparison. Equal means hit, different means the word is not a token.

Short words skip the hashing work: a word of up to 7 bytes is packed into the 64-bit key itself, with its length in the top byte. The same structure holds the merge table of BPE and the added tokens.

Figure 7: Looking up four words in the GPT-2 vocabulary. The index is rebuilt at every load, so the slot numbers change from one run to the next. The token ids don't.

In numbers, for Llama 3:

Figure 8 (animated): Two lookups in GPT-2's vocabulary. PtrHash turns the word into a slot, and one comparison with the word kept there decides: the is a hit, tokenizers lands on the slot of rigid and misses.

Figure 9: Memory a loaded Llama 3 tokenizer keeps in the Rust API, 0.23.2 against v1.0.0-rc.6, with v1 split by component.

PRs: #2188, #2321 (BucketVocabStore / PtrHash) · #2613 (single-pass vocab build) · #2826, #2845 (edge-case & alignment fixes).

Added tokens are known at load time too. v0.23 compiled them into an Aho-Corasick automaton, which grew to tens of megabytes on models with thousands of added tokens.

Added tokens (like Llama 3's 256 special tokens <|begin_of_text|>, <|eot_id|>, <|start_header_id|>, ...) rarely appear in plain text, yet Aho-Corasick forced a state-machine transition on every single byte of input.

BucketAddedVocab groups added tokens by their first byte, one bucket per first byte that actually occurs:

Figure 10 (animated): Finding ModernBERT's added tokens in Pride and Prejudice ([SEP] put in by hand). At load, a first-byte table points < and [ to two buckets; each keeps the prefix its tokens share and, for the byte after it, the possible token lengths. The text is read 16 bytes at a time and windows with neither byte are skipped. A [ is then walked through the structure: prefix, next byte S, length 5, and [SEP] is confirmed in the hash store, id 50282.

PRs: #2612 (BucketAddedVocab) · #2727, #2726 (SSSE3 nibble scan) · #2772 (overlapping false start fix).

BPE merges are expensive. Good news: you can skip them most of the time. In v1, three things stand between a pre-token and the merge loop, tried in this order: fold tables for whole tokens, fold tables for UTF-8 characters, and a word cache.

Fold tables for whole tokens. When a tokenizer loads, we run the merge loop once on the text of every token of the vocabulary. If the token's text tokenizes to the token itself, the token is marked as "foldable". At encode time, a pre-token that matches a foldable token's text will deterministically encode to that token's id: the BPE merges can be skipped and the token id emitted immediately.

For GPT-2, 49,912 of its 50,257 tokens are foldable. For Llama 3 and gpt-oss, all of them are (for Llama 3 thanks to its ignore_merges setting; the proof alone passes 98.48% of them).

Figure 11 (animated): At load, each vocabulary entry that merges back into itself gets marked as foldable. At encode, foldable pre-tokens skip the rest of the pipeline.

Fold tables for characters. A pre-token that is not a whole token goes through the merge loop, which starts from one symbol per byte. In UTF-8, every non-ASCII character takes 2 to 4 bytes, and the first merges usually just glue those bytes back together. So at load, v1 also checks every character: if its bytes always merge into one token before any of them can merge with a neighbouring character (#2775), the character enters the merge loop as a single symbol. A pre-token then starts up to 2 to 3 times shorter. In Figure 12, 一个人 starts as 3 symbols instead of 9 bytes, but 附 stays as bytes, because one of them can merge with 件 first.

For GPT-2, this table is a bitmap of the first 65,536 code points plus a short list of other symbols: 13 KB, instead of 256 KB for a flat table.

Figure 12 (animated): Character folding with Llama 3: 一个人 starts the merge loop as 3 symbols instead of 9 bytes. 附 stays as bytes, because 件 takes one of them.
```

## Source 2

- URL: https://openai.com/index/human-oversight-of-ai-research/
- Characters: 11872

```
December 18, 2026

We believe that people must remain in control of the future⁠—including the future of AI development. If we continue to scale model capabilities without augmenting our capacity for understanding, we risk offloading⁠(opens in a new window) the key decisions shaping AI to AI itself. Making evidence-based decisions, especially regarding safety and alignment, is important for reducing loss of control risks⁠.

We recently published reports on the rapid⁠ adoption⁠ of AI agents to conduct research at OpenAI, and a piece on the importance of preserving human understanding⁠. Today, we build on that work by sharing investigations on the most impactful decisions agents make during the research process, how human researchers oversee them, and how well researchers understand the systems they use.

At OpenAI, agents are not just carrying out experiments for researchers. They increasingly make design decisions that affect what research is testing and how the results should be interpreted.

Excluding bulk workflows, the number of research design decisions Codex made increased 16× from April to November, compared with an 8× increase in traffic.

As researchers leverage agents to carry out their work, they can struggle to understand the decisions their agents make and the details of the systems they rely on.

We asked OpenAI researchers to answer multiple-choice questions on what their agents did in a recent Codex session. For decisions personally rated most important to get right, researchers correctly selected what their agent had done 51 percent of the time (a random baseline would yield 33 percent correct).

When quizzed on how internal research systems work, researchers who joined recently could answer fewer questions than those with longer tenure. We are interested in seeing how this evolves in the future.

Agents can enable better oversight. Employees in charge of making consequential decisions expressed that agents allowed them to gather relevant information while retaining accountability over the final decision.

At OpenAI, agents are used extensively⁠ to write code, run experiments, and conduct data analysis. In doing so, agents make many implementation decisions to complete the researcher’s task. Along the way, agents may also make decisions that alter what an experiment is testing and, as a result, how the results should be interpreted. Understanding the research design decisions agents make is especially important for researchers to draw sound conclusions from their experiments.

To measure the frequency of agent-driven design decisions, we apply a prompted classifier over 150,000 internal context windows1 spanning April 1 through November 302. Due to the increased adoption of agents, Codex made 16× more design decisions in November than in April. Among research staff, 20 percent of all conversations contained at least one agent-driven design decision.

We are especially interested in understanding how consequential these decisions are. To do so, we categorized each design decision into one of five levels.

Individual judgment (L1): a single degree of research freedom. For example, setting a hyperparameter for an experiment.

Methodological judgment (L2): a small number of degrees of research freedom. For example, altering a loss function when requested based on results or applying one or more criteria across a population of samples.

Experimental design (L3): deciding what experiment to run to answer a specified research question. For example, sequencing ablations to identify the cause of an emergent behavior.

Research question (L4): determining the set of hypotheses to investigate to solve a broader problem. For example, methods to improve one aspect of model behavior.

Research direction (L5): determining what problems are worth solving. For example, where to pursue fundamental improvements in core training methodology.

We see large increases in individual, methodological, and experimental design decisions, but have yet to see many examples of the highest-level judgments. Most of the decisions agents make are unlikely to change the core findings of a study. This includes the agent deciding how to calculate confidence intervals or visualize results. Other decisions were more significant and could be costly to undo. In one instance, an agent decided to drop all multimodal data from a pretraining dataset; in another, it changed the shape of the reward in an RL run. In neither instance did the agent tell the user it had done this.

We also measured what happens after an agent makes a consequential decision. For each L2+ design decision in October and November we measured:

If the researcher later objected to what the agent had done (and if so, after how long).

If the agent told the user what it had done in its final answer.

Researchers later objected to about 6 percent of all decisions their agent made. However, a low objection rate does not tell us that the agent is making good decisions: it could be that the researcher is simply unaware of what their agent did. Codex disclosed just under half of the decisions it made in its final answer. The median time from an agent making a decision to the researcher later objecting was 1.5 hours; 35 percent of objections came more than six hours after the fact.

In addition to quantifying how often agents are making research design decisions at OpenAI, we measure whether researchers understand the decisions made in their own Codex sessions.

We asked OpenAI researchers to answer multiple-choice questions on the decisions their agents made in a recent Codex session3. Each question referenced a design decision and asked, “Which of the following did your Codex do?” The respondent could select one of three possibilities, or say if they’re unsure or do not understand the question. We also asked the researcher to assess, in their view, how important the decision is on a scale of one to seven4. 94 OpenAI researchers answered a total of 540 comprehension questions.

Overall, researchers self-reported being unsure what their agent had done 43 percent of the time. Among comprehension questions they attempted (excluding “not sure,” “don’t understand,” and skipped responses; 266 total), they answered 45 percent correctly.

For the decisions researchers gave the highest possible importance rating (7 on a scale of 1 to 7), they were much less likely to report being unsure (9 percent). Yet their accuracy did not meaningfully improve, with 51 percent of attempted questions answered correctly. Researchers may have struggled because Codex only disclosed 60 percent of these decisions.

At the end of the survey, we also asked respondents to self-assess, “In general, how good of a handle do you feel you have on what your Codex is doing? Very poor, poor, moderate, good, or very good.” The most common response was moderate (39 percent) or good (35 percent), with no one selecting very poor. However, we found no statistically significant difference between any of the groups in terms of performance on the comprehension questions (p = 0.59), with scores ranging from 41 percent to 49 percent. This highlights potential limitations of self-reported measures of oversight and understanding.

While our study suggests researchers struggle to answer comprehension questions about decisions their agents made, this only gives a limited window into one part of the research process. Many experiments are low stakes and results that are particularly important receive additional scrutiny before influencing some major decision. Additionally, our survey asked researchers about their agents' work after the fact, which may not be representative of what they knew at the time of the session. Still, we consider these important measures of oversight and a useful starting point to build from.

We also asked employees multiple-choice questions about core pieces of research infrastructure. The quiz asked about how GPUs are scheduled within an allocation, how components of our RL infrastructure interact, cross-cluster sampling, and more; researchers answered the questions relevant to their week-to-week work. We also provided an “I don’t know” option to disincentivize guessing.

201 researchers participated, with at least 30 respondents per tenure cohort. As expected, longer-tenured researchers selected “I don’t know” less than recent joiners. Among questions researchers chose to attempt, accuracy increased monotonically with tenure, from 46.7 percent to 66.8 percent.

While agents may allow new hires to be productive without developing the same understanding of the underlying systems previously needed, we’d expect familiarity with these systems to increase with tenure regardless of agent use. These results provide a baseline for tracking how well researchers understand the systems they rely on. We’d like to repeat this survey to see how researcher understanding evolves in the future as agent adoption increases.

Beyond researchers understanding their own experiments, there are many layers of review when deciding how to train or deploy a frontier AI model. To understand how agents are shaping this broader review, we interviewed ten employees who make consequential decisions in this process. Their responsibilities spanned assessing whether a model is safe for deployment, determining whether to integrate a change to how models are trained, and judging whether a safety case⁠ is acceptable.

We found that decision makers rely on agents for information gathering and verification. Interviewees said this delegation speeds up and, in many cases, improves the process of consolidating context to make an informed decision. Tasks like identifying relevant samples to read, plotting results, and pulling historical data can be done much faster. In cases where the model made an incorrect assumption without a human realizing at the time, joint human and AI oversight can help catch these errors. However, these workflows rely on agents to present information faithfully, and interviewees may not notice omissions or misrepresentations. Further work is needed to measure how often such errors go undetected and how that risk changes as agents take on more work autonomously.

Interviewees described strong incentives to scrutinize consequential decisions. Misinterpreting the evidence could derail an expensive training run or lead us to deploy a model that falls short of our safety standards. Even when agents could perform much of the analysis, interviewees felt that independent human judgment remained worth the cost.

When asked about how human oversight may evolve with more capable models, some interviewees expected capability jumps in areas like writing to make oversight easier, while others voiced openness to models surpassing human judgment in the future. These interviews are by no means fully comprehensive, but we share them to provide a point-in-time picture of how rapid adoption of AI agents has changed consequential decision-making processes within OpenAI.

Maintaining oversight of AI development has always been challenging. It is a complex, industrial-scale process with many moving parts. The rise of AI agents, which accelerate development and autonomously complete research tasks, can compound this challenge. Our findings suggest that researchers can struggle to keep track of their agents' decisions, even when they consider them important. More research is needed to establish how effective current oversight practices are and how far they can scale as models become more capable.

At the same time, agents can help people oversee increasingly complex research by gathering evidence, surfacing mistakes, and making results easier to understand. Existing checks to ensure experimental validity and maintain individual accountability can improve the strength of oversight.
```

## Source 3

- URL: https://www.anthropic.com/news/an-update-on-independent-evaluators
- Characters: 5918

```
Policy

Dec 15, 2026

Last month, we committed to stronger independent, third-party assessment of our models and safety practices. We also signed the White House Accord on Super Intelligence, in which companies pledged to partner with independent external auditors or evaluators. Today, we’re announcing that we’ve started to give employee-like access to a team from METR, a nonprofit that evaluates frontier AI models.

METR will publish the results of its risk assessments. Over the past year, we’ve worked with METR on several reviews of our Risk Reports. We’re also working with SecureBio and Accenture as evaluators, and are in early discussions with several other organizations, including Hugging Face.

Here, we explain our approach to working with evaluators.

As models have become more powerful, they’ve required stronger safeguards and more challenging risk assessments. We want to be publicly accountable for the decisions we’re making. But we can’t publicly share all the information relevant to our safety work. Some of it could be useful to malicious actors, or is commercially sensitive, like compute or training information. Instead, we’re giving third-party evaluators deep access to our information, and are having them share evidence and reasoned conclusions about the risks involved in building our models. We aim to close the gap between what evaluators understand about a frontier AI company’s systems and what the company itself understands.

To evaluate frontier models, evaluators need the following:

Although the analogy isn’t exact, bank supervision operates on similar logic. Banks know more about their own risk positions than outsiders do, so regulators assign resident examiners to work inside the largest banks. If a bank’s risk-taking could threaten the public, third parties try to see that in advance.

For the AI industry, this is a step toward robust safety oversight. We’re moving quickly with multiple evaluators and learning actively about what kinds of partnership work. We’re committed to sharing updates as we go.

We’ve onboarded six METR employees with company hardware, office space, and access to internal tools and systems that are roughly on par with what our own risk assessment teams have access to. Outside a small number of clearly defined categories (e.g., data about customers, attorney-client privileged information, or information about our model architectures), Anthropic employees are encouraged to share information with them just as they would with a fellow employee working on alignment risk.1

METR will publish its analysis of our risk levels, incidents, or practices. Anthropic can’t veto publication, but we can require them to redact information if it falls into predefined categories such as reproducing confidential IP. (Anthropic ultimately decides what information does and does not fall into these categories, although METR reserves the right to make certain statements about the level of access and information it received.)2

Our engagement with METR is limited to a small team operating under enforceable agreements. Other METR employees are siloed from that team’s work, including researchers who work with us on other projects. Embedded evaluation gives a few qualified people working under Anthropic’s security standards a close view of how we operate. It’s not a way for other organizations to obtain our information, or that of our customers and partners.

We’re working on several other partnerships. Because these other partnerships are still in early stages, we’re providing these evaluators with more limited information, and they have more limited publication rights. Our goal with these early engagements is to make sure that our partners protect confidential information and have the requisite resources and expertise to evaluate our models. As partnerships progress and we build trust, we hope to fully embed more independent evaluators.

We’re developing three tiers of access for evaluators. Over time, we hope to have several evaluators at the third tier, with each team publishing their own analysis of our risk posture and key decisions.

In the first tier, evaluators conduct narrowly scoped risk investigations. We decide what access to provide a first-tier evaluator, and evaluators can publish their findings with our approval.

In the second tier, evaluators can publish without our approval, and they have access to more information. We can still require removal of specific categories of information, though evaluators can publish their views on whether our redactions were justified.

The third tier is the arrangement we’ve described with METR, with employee-like access and publication rights similar to those of the second tier.

SecureBio is in the process of reviewing the chemical and biological weapons chapter of our August Risk Report, after completing and publishing a pilot review of our previous risk report. After this review is complete, we will consider moving to projects with increased access.3

With Accenture and Faculty, we're working toward an ambitious partnership that includes evaluating and red-teaming models, conducting alignment assessments, testing model safeguards, and building capabilities across our organizations.

We’re embedding evaluators voluntarily, and we believe every frontier AI company should do the same.

01Because these evaluators (like bank examiners) may also work with other companies, we exercise caution around the possibility of inadvertent leaks. Information about architectures presents a high risk of inadvertent leaks, and its relevance to risk assessment is typically low. When it is highly relevant, we will generally seek to share it, though this will require explicit internal approvals.

02Updated on October 16 to clarify METR's current project terms with Anthropic.

03Updated on October 15 to clarify SecureBio's current project terms with Anthropic.
```
