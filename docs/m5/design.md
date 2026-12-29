# M5 design note

What we built, why, and where it differs from the brief. The plan is in [plan.md](plan.md) and every
open point is in the [gap log](../gap-log.md), from row 208.

## How it fits together

```text
Chat screen -> chat (writes the reply) -> assistant -> gateway -> provider that the user chose
                                              |            |
                                              |            +- order, tries, fallback, costs
                                              +- tools -> calendar, tasks and notes of M2 and M3
```

| Question | File in `server/app` |
|---|---|
| Which providers, models and prices are there, and where is the key? | `core/providers.py` |
| Which model is asked, and what if it fails? | `services/gateway.py` |
| What do some providers want that the others do not? | `services/compatible.py` |
| What does each assistant know, and what may it do? | `services/assistants.py` |
| May the user change to this model? | `services/choices.py` |
| What did it cost? | `repositories/usage.py` |

## One question, step by step

1. The user writes "Move the review to Friday" to the calendar assistant.
2. The assistant puts together its instructions, what it should remember, and the chat so far.
3. The gateway asks the default model. If it is too slow or fails, the gateway tries again and then asks the
   next model.
4. The model wants to use the tool `read_calendar`, and then `change_event`. Lumi runs them. The model never
   touches the data itself.
5. The service of M3 moves the event. From its answer, Lumi makes the card.
6. The model writes its reply, and the cost of all calls is shown below it.

## Main decisions

| Decision | Reason | What we gave up |
|---|---|---|
| A provider is a line of data: name, address, name of the key, and one of two languages | Any provider can be added, without new code | Special features of a single provider |
| One line, `LLM_API_KEY`, takes any key, and Lumi knows the provider by the form of the key | The user only pastes a key | Mistral and DeepSeek need a second line, because other companies use the same form |
| Prices are in the code, and the user can correct them | Most providers do not tell their prices by program | A price can be old until somebody corrects it |
| If a model fails in the middle, the next one starts the reply again | Two halves by two models do not fit together | The first half is paid for and lost. It is listed in the costs |
| A model that failed is asked last for a minute | Not every message waits for the same slow model | It may have recovered earlier |
| The private notes that a model sends with its answer go back to it, but are not saved | Google and DeepSeek refuse to go on without them after a tool was used | A small class of our own beside LangChain |
| Tools show short names such as `e3` to the model | Models mistype long ids | A name holds only for one reply |
| A change that has begun is finished, also after "Stop" | Half a change is worse than a late one | "Stop" can come too late for a change |
| Older messages are summed up only when a chat gets long | The short version costs a call too | Details of an old message can get lost for the model. The user still sees everything |
| Each version of the instructions has a code, saved with every call | It shows which wording gave which answer and cost | It does not say which is better. That comes in M10 |

## What we checked

- 645 tests of the server and 214 of the client. None uses the internet or a real model.
- The screens in a real browser, with a small program on this computer in place of a provider: adding models,
  a refused one, a dearer one, cards, a fallback, and all models failing.
- The nine real providers with an invented key: each address is right, and each refusal is understood.
- Google Gemini with a real key: chats, adding and changing a task, and remembering a wish all worked.
- **Not checked:** a real answer of the other providers. The first use of each one should start with a check on
  the **Models** screen.
- The first screen loads 158 KB of compressed code. Chat, Models and Usage & cost load the rest when needed.
- Loading the libraries makes the start of the server about 0.6 seconds longer.

## Where we differ from the design

- The Models screen also shows providers without a key.
- The assistant is chosen above the message box, and can change in the middle of a chat.
- Without any key, chat still searches the notes and tasks, as in M4.

## Known limits

- Prices were checked on 29 December 2026. Those of Anthropic, OpenAI and Google come from their own pages, the
  others from a public list. The invoice of the provider is what counts.
- If a provider does not count the tokens, or a reply is cut off, the cost is an estimate, and the list of calls says so.
- The monthly budget only informs. It does not stop anything yet.
- Lumi cannot protect what the user sends to a provider. The rules of that provider apply to it.
- Going back to the previous release loses the costs and the user's own models. The command says so first and
  makes a backup.

## Demonstration

Set up Lumi as the README describes, load the sample data, and put a key of any provider behind
`LLM_API_KEY=` in `.env`. Then:

1. **The key:** open **Models**. Your provider is "Ready", without a restart.
2. **A chat:** in **Chat**, ask the general assistant something. The cost is below the answer.
3. **A change:** choose **Calendar** and write "Add lunch with Asha tomorrow at 1 pm". A card shows the event.
   Follow its link, then write "Make it 2 pm instead".
4. **Several matches:** ask **Tasks** to finish "the report", with several such tasks. It asks which one.
5. **A memory:** write "Remember: never schedule anything on Fridays". Start a new chat and ask for a meeting on
   Friday.
6. **A wrong model:** in **Models**, add one with an invented name. Lumi refuses it and says why.
7. **A dearer model:** make a much dearer one the default. Lumi asks first.
8. **Another provider:** replace the key in the same line with one of another company. The next answer comes from
   its model.
9. **A fallback:** add the key of a second provider under its own name, and change a letter of the first one. The other
   one answers, and the reply says so.
10. **All fail:** switch off the network and send a message. The error lists each try. Old chats still open.
   Switch it on again and choose **Send again**.
11. **The costs:** open **Usage & cost**. Open an answer to see each call, and what was sent.
12. **Compare:** in **Models**, ask two models the same question.
