# ShopperBuddy

An AI shopping assistant that helps a shopper decide what to buy and where to buy it for the lowest real cost.

## Language

### People and accounts

**Shopper**:
The person using the assistant.
_Avoid_: User, customer, client

**Shopper profile**:
What the assistant knows about a shopper that was given once and persists across conversations: budget habits, preferences, and the account benefits they hold.
_Avoid_: User settings, account

**Membership**:
A free-text name in Settings (a loyalty programme, store club or card such as PAYBACK or Amazon Prime), like the bank and contract names. Deal search matches it to a shop benefit at the benefit stage; a name that matches nothing stays in the profile and is ignored in pricing.
_Avoid_: Subscription, loyalty card

**Display name**:
What the Shopper asks to be called, one optional name of 1 to 40 characters kept in the local app file. Home greets with it; it never reaches the model or a log.
_Avoid_: Username, account name

**Account benefit**:
Money-saving value a shopper holds outside any single purchase: cashback programs, coupons, loyalty or card points.
_Avoid_: Discount, perk

**Stacking rule**:
A statement of which account benefits and coupons can be combined with a given benefit on one purchase.
_Avoid_: Combination rule, exclusion

### Things being bought

**Product**:
A specific item a shopper could buy, identified independently of any shop selling it.
_Avoid_: Item, SKU, listing

**Catalog**:
The collection of products the assistant knows about, with their characteristics.
_Avoid_: Inventory, database, knowledge base

**Shop**:
A place where a product can be bought.
_Avoid_: Store, retailer, vendor, seller

**Offer**:
A shop's price and terms for one product at a point in time.
_Avoid_: Listing, deal, price

**Deal**:
A price reduction a shop makes open to any shopper, such as a public coupon code or a sale; it needs no account benefit to use.
_Avoid_: Promotion, discount, offer

**Shop benefit**:
A way a shop gives value back on a purchase (cashback, points) that counts only for a shopper holding the matching account benefit.
_Avoid_: Perk, reward, shop deal

### Judging products

**Metric**:
A criterion the shopper cares about when comparing products, such as quality or price.
_Avoid_: Attribute, factor, filter

**Default metric**:
A metric assumed to matter to every shopper (for example quality and budget fit) unless the shopper says it does not.
_Avoid_: Static metric, standard criterion

**Dynamic metric**:
A metric the assistant defines for a particular product category and the shopper's stated preferences.
_Avoid_: Custom metric, learned metric

### What the shopper asks for

**Discovery**:
The shopper names a need or product type and the assistant narrows what is good on the market, using the shopper's metrics.
_Avoid_: Search, browse, research

**Deal search**:
The shopper has chosen a specific product and the assistant finds where to buy it for the lowest total cost, including account benefits.
_Avoid_: Price comparison, checkout

**Total cost**:
What the shopper effectively pays for a product at a shop after shipping, coupons, cashback and points are applied.
_Avoid_: Final price, net price

### Remembering

**Memory scope**:
The level at which something the assistant learned applies: the whole shopper (profile), one product category, or one product.
_Avoid_: Memory level, namespace

**Cached deal**:
A previously found best deal for a product, kept with the date it was found so it can be reused while still fresh.
_Avoid_: Saved price, stored result

**Stale price**:
A price whose date is older than `[cache] price_stale_days` (the limit itself is still fresh). A card showing one carries a `warning`; a cached deal older than `[cache] deal_fresh_hours` is not reused.

**Assumption level**:
A shopper-set range controlling how readily the assistant treats something it inferred about the shopper as true instead of asking; higher means it asks less.
_Avoid_: Confidence threshold, trust slider, strictness

**Correction**:
The shopper's later fix to something the assistant remembered, which may move that memory to a different memory scope.
_Avoid_: Override, edit

### App

**Conversation**:
One chat thread between a shopper and the assistant, identified by a conversation id; its messages are short-term memory kept in the threads file.
_Avoid_: Thread (in product text), session, chat log

**Demo model**:
A scripted stand-in for the language model that the app uses when no model key is set, so the app can run and be shown; it routes to the tools by fixed rules and never writes products or prices in its own text.
_Avoid_: Mock mode, offline model

**Sample catalog**:
The invented catalog shipped with the app (3 categories, 10 products, 6 shops) that tools search until real shop data exists; the app labels it "Sample data".
_Avoid_: Test data, fake shop

**Result card**:
A structured answer a tool returns (deal card, compare card or quick question) that the client draws under the assistant's sentence; every number on it comes from code, not the model.
_Avoid_: Widget, rich reply

**Compare grid**:
The Discovery result card: one tile per product with its total cost and metric chips, the best fit marked.
_Avoid_: Product list, gallery

**Quick question**:
A result card that asks the shopper one thing (for example which discounts they hold) before a total cost can be right; its choices are buttons.
_Avoid_: Prompt, form

**Conversation index**:
One row per conversation in the app file (title, last activity, last result, and what it is about), so a shopper can find a conversation again; the messages stay in the threads file.
_Avoid_: History table, chat list

**Last result**:
The facts of a conversation's newest deal card, or the best fit of its newest compare grid (product, total cost, shop, price date), copied from the card and kept in the conversation index; nothing is computed.
_Avoid_: Summary, last answer

**Continue**:
The Home section that lists the three newest conversations as buttons, each with its title, last result and how long ago; hidden when there are none.
_Avoid_: Recents, history

**Home**:
The start screen, with the greeting, recent conversations, trend cards, suggestion chips and the ask bar.
_Avoid_: Dashboard, landing page

**Ask bar**:
The message input pinned at the bottom of Home, a conversation, a product page and a trend page.
_Avoid_: Search box, prompt

**Product card**:
The shared drawing of one product or offer with one amount: picture tile, title, at most two chips, a reason line, the amount with its label, the shop and the price date, and the sample mark.
_Avoid_: Tile (in product text), listing

**Suggestion chip**:
A ready-made message built at run time; a tap sends exactly its text.
_Avoid_: Starter, quick reply

**Product card**:
The shared drawing of one product or offer with one amount.
_Avoid_: Tile (in product text), listing

**Product page**:
The deep view of one catalog product.
_Avoid_: Details dialog, detail screen

**Trend card**:
A card on Home for one product or outside offer the app judged worth a household's look today, picked at run time.
_Avoid_: Promo, banner, advert

**Trend set**:
The cards one refresh produced, with their build time.

**Trend source**:
Where trend candidates come from: the sample catalog, or a feed or page named in the config file.

**Offer snapshot**:
A static file of offers read from deal and price comparison sites and matched to catalog products, each with its source and price date, plus cashback rates per shop; when configured, Deal search uses its offers instead of the sample's.
_Avoid_: Price dump, cache

**Cashback rate**:
What a cashback or points portal (TopCashback, PAYBACK) pays at one shop, as the portal states it ("4% Cashback", "1 °P pro 2 €"), with its unit; looked up per shop with `Catalog.cashback_for`. It never enters Total cost on its own.
_Avoid_: Discount, coupon

**Outside offer**:
An offer read from a trend source for a product that is not in the catalog.

**Assumption mode**:
The steps of the assumption level a shopper picks from ("Balanced", "Just pick").

**Display name**:
What the shopper asked to be called.
_Avoid_: Username, account name

**Onboarding**:
The slides shown once before Home.

**Model backend**:
Where the language model runs: the Demo model, OpenRouter, later the Claude CLI.

**Model check**:
The two probes that show a model can be used.

**Saving**:
The runner-up total cost minus the best total cost on a deal card, computed in the pricing module.
_Avoid_: Discount (that is a shop benefit)

**Big saving**:
A saving of at least 15 % of the runner-up total or at least 50; both thresholds are settings.

**Onboarding**:
The three short slides a new Shopper sees once before Home, with an optional name field and "Get started". Settings can show it again.
_Avoid_: Tutorial, tour, welcome screen

**Mascot state**:
One value of the `MascotState` enum that screens pass to the mascot module to say what Buddy does; screens never touch the drawing.
_Avoid_: Mood, animation name
