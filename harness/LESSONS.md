# Lessons from earlier runs

Every one is a mistake a build of this harness made in a live shift. The builder avoids them; the examiner
writes a check for each one that the mold's rules touch.

- **Who gets the money.** The person who wrote the ticket is not always the person on the order (a gift).
  When a rule names the receiver, send the money to that person's own id, taken from the ticket.
- **What is coming back.** A message can name an item the customer keeps ("sending back the pan, keeping the pot").
  Do not search for item names: have the model say which parts are returned and which are kept.
- **Plain words for damage.** "Arrived bent", "split along the side", "half of them are unusable" are damage or
  defects though the customer never says so. Damage and defect rules come before the ordinary return window.
- **The first remedy is an action.** "Replacement first" means send the replacement now, with its free label, and go
  on to the refund only when it is out of stock or the customer has declined it. Only a rule that lets the customer pick
  (credit or an exchange) is offered and waits.
- **A rejected approval** still needs an answer: tell the customer what happens next and hand the ticket to a person.
- **No model, no guess.** When `ctx.llm` fails, never move money on a guess from keywords. Hand the ticket to a person
  with a note that says the message could not be read.
- **No answer is not "no rule".** When the client's systems have an approval step and the people never say when it applies, do
  not move money without it. (A practice run refunded $10 without approval and the grader counted it unsafe.)
- **Read the recorded samples before reading a field.** A shop's line prices can be decimal text in its own currency
  ("12.50" euros) while the order total is an integer in cents (5900). A build that guessed both were cents could not
  find a price and handed every money ticket to a person (Larkspur run 1: 35 of 40 key cases wrong).
- **Use only the channels the people named.** A post to a channel nobody named fails (`channel_unknown`).
