# M6 design note

What we built, why, and where it differs from the brief. The plan is in [plan.md](plan.md) and every
open point is in the [gap log](../gap-log.md), from row 236.

## How it fits together

```text
Allowed folder -> readers -> passages -> index.db (words, meaning, names, tables)
                                             |
Question -> search by words + by meaning -> merge -> rank again -> best passages
                                                                      |
            answer with numbered sources <- Lumi checks it <- language model
```

| Question | File in `server/app` |
|---|---|
| How does each kind of file become short passages? | `services/readers.py` |
| How does the index follow the folder, and what if Lumi stops? | `services/knowledge.py` |
| What is stored, and how is damage found? | `repositories/index.py` |
| How are texts with the same meaning found? | `services/meaning.py` |
| Which passages fit, and why in this order? | `services/retrieval.py` |
| How is an answer written and checked? | `services/answers.py` |
| Where do documents disagree? | `services/contradictions.py` |
| Who worked with whom? | `services/connections.py` |
| How good is the search? | `services/quality.py` |
| What can the assistants in the chat do with documents? | `services/document_tools.py` |

## One question, step by step

1. The user asks "How much money was approved for Alpha?".
2. Lumi looks whether files have changed since the last time, and reads those again.
3. It searches twice: for the words, and for passages that mean something similar. "Money" also finds "budget".
4. Both lists are merged. The best passages are ranked again by meaning, words, heading and age.
5. If nothing fits, Lumi says so. No language model is asked, so this costs nothing.
6. Otherwise the model gets at most ten numbered passages and the rule to use nothing else.
7. Lumi checks the reply: each number of a source must exist, each quote must be in the passage, and each number
   in the text must be in a source or is marked for checking.
8. If two of the passages disagree, both appear below the answer.

## Main decisions

| Decision | Reason | What we gave up |
|---|---|---|
| The index is a file of its own, `index.db` | It can be deleted and built again at any time. What the user has decided stays safe in `lumi.db` | One more file |
| SQLite does the search by words, and a plain comparison does the search by meaning | No extra server. With one user, comparing all passages is fast enough | It would get slow with millions of passages |
| The model for meaning runs on this computer | Indexing sends nothing anywhere, and is free | 90 MB to download once, and it is best in English |
| Each file is saved together with its passages in one step | After a crash, no file is half there or there twice | Slightly slower than saving many at once |
| A file is read again only if its size or time has changed, and its content too | A second run takes seconds | A program that changes a file but keeps both its size and time is not noticed |
| The gate of M3 is asked while listing, while reading and again before showing | An old index can never give away a closed folder | A little work for each question |
| Rules find contradictions, not the language model alone | It is free, works for the whole folder, and can be explained | Only clear statements with a number or date are compared |
| Rules find people and projects, and each connection shows its sentence | A wrong guess about people is worse than none | Names that no document states clearly are missed |
| Sums are worked out by code | Language models make mistakes when they calculate | The tables assistant offers only fixed operations |
| The score is 1 for the first place, a half for the second, and 0 after the fifth | One number that is easy to follow. It asks no language model | It measures the search, not the wording of an answer |

## What we checked

- 705 tests of the server and 227 of the client. None uses the internet or a real model.
- The sample folder with 16 files and 25 questions: score 0.98 with both ways of searching, and 0.82 by words only.
  Both unreadable files are named, and exactly the three contradictions in it are found.
- A folder with 3,000 generated files (6,000 passages): the first run took about 6 minutes, and a second one without
  changes 2 seconds. A question needs about a tenth of a second for the search. Lumi answered in the meantime.
  One sentence hidden in it was found.
- The screens in a real browser, with a small program on this computer in place of a provider: answers, half
  answers, nothing found, all models failing, sources in the chat, light and dark, 320 to 2560 px.
- Lighthouse for the new screens: performance 96 to 100, and 100 for accessibility, best practices and SEO.
- **Not checked:** answers written by a real language model, and a folder near the limit of 20,000 files.

## Where we differ from the design

- The Documents screen also lists files that were read with gaps, such as a table with a wrong column name.
- "Mark A as correct" can be taken back with "Decide again".
- A source opens the passage inside Lumi. "Open the file" shows text files in Lumi, and the folder of all others.
- The chart also has a table with the same numbers, for screen readers and for exact values.

## Known limits

- Text in pictures is not read. Scans are listed under "Could not read".
- The limits for "nothing fits" were tuned with the sample questions, so its score there is a little flattering.
  The user's own question set is the real test.
- Contradictions about words, such as "approved" and "refused", are found only if the language model notices them
  in an answer. In one run, at most 3,000 statements are compared.
- `.doc`, `.xls`, `.pptx` and OpenDocument files are listed as not readable yet.
- Very common names can be taken for the same person.
- Going back to the previous release loses the question set, the scores and the decisions about contradictions.
  The documents themselves are never changed.

## Demonstration

1. Download the model once, as the [README](../../README.md#documents) describes, and start Lumi.
2. In a second terminal, write the sample folder and add its 25 questions:

   ```powershell
   cd server
   .venv\Scripts\python -m tests.sample_documents D:\LumiDemo
   ```

3. **Files:** allow `D:\LumiDemo\research`. The folder `accountant` next to it stays closed on purpose.
4. **Documents:** choose "Add folder to index". Two files cannot be read, and Lumi says why.
5. **Ask your documents:** "What is the total budget for Alpha?" shows both numbers and the contradiction.
   Open a source, and the words are marked.
6. Ask "What is the wifi password of the office?". Lumi could not find it, and does not guess.
7. Ask about the invoice of the accountant. Nothing from the closed folder appears.
8. Change a number in `projects\alpha\charter.md` and ask again. The new number is there.
9. **Contradictions & quality:** press "Run my question set".
10. **Chat:** choose **Tables** and ask "What did we spend on travel, by person?". Choose **Documents** and ask
    "Who worked with Maya Rao?".
