# M5 plan: language models and first assistants

**Goal.** Lumi talks to the user through the language model of their choice, acts on their calendar and tasks,
goes on when a model fails, and always says what it cost.

## What we build

| Part | Outcome |
|---|---|
| Gateway | One door for every call to a model. The rest of Lumi does not know which company answers |
| Any provider | The user puts a key into `.env`. Nine providers are known, and any other one needs only its address |
| Models and prices | A list that the user can extend and correct |
| Safe change of the model | A new model is tried first. The user is stopped if it does not work, and warned if it is much dearer or stronger |
| Fallback | More tries, then other models, by rules that the user can change |
| Costs | Every try is recorded with its tokens and its exact cost, also a failed one |
| Four assistants | General, personal, calendar and tasks. They change data only through the services of M2 and M3 |
| Memory | Lasting wishes, and a short version of what was said early in a long chat |
| Client | Chat with assistants and cards, a Models screen, and a Usage & cost screen |

**Stretch items included:** the same question to two models, side by side.

## Key decisions

- **Most providers understand one of two languages,** that of Anthropic or that of OpenAI. So a provider is
  only a name, an address and the name of its key.
- **One line in `.env` takes a key of any provider.** Lumi sees by its form whose it is. If that is not certain, it
  asks, because a wrong guess would send the key to the wrong company.
- **Lumi reads `.env` again when it changes.** A new key works without a restart.
- **Only the gateway tries again.** The libraries do not, or nobody could say what was tried and paid.
- **Money is counted in whole numbers,** in a unit so small that no price has to be rounded. The server adds up,
  and the client only shows.
- **An answer is text from outside.** The client shows a small part of Markdown, and never HTML or images.
- **New libraries:** LangChain and LangGraph with the packages for the two languages, as the brief asks. The
  client needs none.

## Risks

| Risk | How we reduce it |
|---|---|
| A key becomes visible | It stays in one object. Logs and errors are cleaned, and tests search all answers, logs and the database for it |
| A model says that it did something, but did not | The cards come from the services, not from the words of the model |
| Something is done twice after a retry | The id of each change is made from the reply and its values |
| The assistant picks the wrong one of several "reports" | Tools show all that fit, and the instructions say to ask |
| A model goes round in circles and costs money | At most 12 calls for one reply |
| Text in a note gives the assistant orders | Results of tools count as data, and each assistant has only the tools that it needs |
| Costs do not add up | Exact numbers, one table, and one place that adds up |

## Assumptions

- The user has an account with at least one provider, or runs a model on this computer.
- Providers change their models often. Therefore the list can be changed without a new release.

## What the brief does not say

The open points and our answers are in the [gap log](../gap-log.md), from row 208. The main ones are what
"notably" stronger or dearer means, what happens to half an answer when its model fails, and how long the text
of the calls is kept.

## Done when

1. One key in `.env`, of any known provider, is enough to chat.
2. A model that does not work cannot become the default, and a much dearer one needs a second yes.
3. If a model fails, another one answers, and the user sees what was tried and what it cost.
4. If all fail, one clear error lists every try. The message is not lost.
5. "Move the review to Friday" moves it and shows a card with a link. The version from before is kept.
6. A wish such as "never on Fridays" still counts after a long chat and after a restart.
7. The costs of all calls together are exactly the total.
8. Old chats can be read without the internet.
9. No key is in any answer, log or database. No test calls a real model.
10. All earlier checks still pass, and the new screens reach the same scores as the others.
