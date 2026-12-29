# M6 plan: knowledge and answers with sources

**Goal.** The user asks about their own documents and gets an answer that they can check. Lumi stays inside the
allowed folders, keeps up with the files, and says so when it does not know.

## What we build

| Part | Outcome |
|---|---|
| Readers | Text, Markdown, CSV, Word, Excel and PDF files become short passages that remember their place |
| Index | A second database file, next to the user's data. It only holds what can be read again from the files |
| Index job | Runs like an import: progress, cancel, and it goes on after a crash. Unchanged files are skipped |
| Repair | Finds damage and reads only the damaged files again, or builds the whole index anew |
| Search | By words and by meaning. Both lists are merged and ranked again, and each place can be explained |
| Answers | Written by the language model from numbered passages. Lumi checks each number, quote and source |
| Contradictions | Found while indexing and while answering. Both sides are shown, and the user decides |
| Connections | Who worked with whom on which project, each with the sentence that proves it |
| Quality | The user's own questions, a score for each run, and a chart over time |
| Three assistants | Documents, research and tables, in the chat |
| Client | Documents, Ask, and Contradictions & quality |

**Stretch items included:** the state of the index, why a passage has its rank, and filters by type and date.

## Key decisions

- **Meaning is compared on this computer,** with the small model all-MiniLM-L6-v2. No text of a document is sent
  anywhere to be indexed. The model is downloaded once, with a command.
- **Lumi works without that model and without a language model.** Then it searches by words only, or shows the best
  passages without an answer.
- **The gate from M3 is asked at every step:** while listing, while reading, and again before anything is shown.
- **Numbers from tables are worked out by code,** never by the language model.
- **New libraries:** sentence-transformers for the meaning, and pypdf for PDF files. Word and Excel files are read
  with our own code. The client needs none.

## Risks

| Risk | How we reduce it |
|---|---|
| Something from a closed folder appears in an answer | Search leaves out every file that does not pass the gate now, and removing a folder removes its passages |
| The answer sounds right but is not | Sources that do not exist are removed, quotes must be in the passage, and unknown numbers are marked |
| A file changes while it is read, or after it | Its size and time are compared before and after. Before an answer, changed files are read again |
| The laptop dies | Each file is saved together with its passages in one step |
| A document gives the assistant orders | Passages count as data, and these assistants cannot change anything |
| Two drafts disagree and one wins silently | Lumi compares statements about the same thing and shows both |
| A damaged or huge file stops everything | Sizes and times are limited, and one bad file never stops the others |

## Assumptions

- Most documents are in English. Other languages are found by their words, but less well by meaning.
- One user has up to about 20,000 files.
- Text in pictures is not read. Such files are listed, so that nobody relies on them.

## What the brief does not say

The open points and our answers are in the [gap log](../gap-log.md), from row 236. The main ones are which files
count, what a good score is, when Lumi says that it found nothing, and what happens to a contradiction after the
user has decided.

## Done when

1. Asking about the folder gives an answer whose sources open at the right words.
2. A question with half an answer says which half is missing. An unknown one gets "I could not find this".
3. Two documents with different numbers are shown side by side.
4. Nothing from a folder next to or above the allowed one can be found, also through a link or an old index.
5. Editing, moving or deleting a file changes only its own passages.
6. After a crash, the job goes on where it was, and nothing is there twice.
7. A damaged index is noticed and can be repaired.
8. The score of each run is kept, and two runs are compared on the same questions.
9. "Who worked with whom" is answered from sentences that say so.
10. All earlier checks still pass, and the new screens reach the same scores as the others.
