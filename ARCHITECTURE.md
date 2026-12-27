# Architecture and invariants

## System

```mermaid
flowchart LR
 Web[Static browser] -->|NDJSON chat| API[FastAPI]
 API --> Agent
 Agent -->|SDK via ASGI| MCP
 External[Official SDK] -->|HTTP /mcp| MCP
 Agent -.optional intent.-> Gemini
 MCP --> Commerce --> Store[(SQLite or PostgreSQL)]
 Commerce --> Catalog[Bundled JSON]
 API -->|SSE| Web
```

One process exposes multiple interfaces. Internal SDK requests enter the same ASGI endpoint without an outbound TCP connection. External tests exercise the network path. Only catalogue facts and deterministic policy govern checkout. The browser has no model credentials.

## Database

```mermaid
erDiagram
 USERS ||--o{ ORDERS : owns
 USERS ||--o{ CHAT_REQUESTS : deduplicates
 USERS ||--o| LOGIN_ATTEMPTS : limits
 USERS { string uid PK
 string body
 string token
 string share }
 ORDERS { string owner FK
 string id
 string snapshot }
 CATALOGUE { string id PK
 string record }
 MIGRATIONS { int version PK }
```

The user JSON aggregate holds profile, cart, restrictions, pending approval and dialogue state. Orders have a composite owner and ID key. Catalogue imports are verified separately. A single aggregate simplifies atomic validation but serializes edits per owner and makes analysis harder. SQLite serializes writers across owners too.

## Decision process

```mermaid
flowchart TD
 Parse --> Capture[Apply tightened safety]
 Capture --> Ambiguous{Unresolved?}
 Ambiguous -->|yes| Ask[Ask one question]
 Ambiguous -->|no| Action{Intent}
 Action -->|approval| Pending[Check pending preview]
 Action -->|find or edit| Search --> Verify
 Verify -->|options only| Ask
 Verify -->|eligible request| Edit --> Preview
```

## Tool execution

```mermaid
sequenceDiagram
 participant C as ClientSession
 participant M as Streamable HTTP
 participant S as Commerce
 C->>M: initialize and list tools
 M-->>C: input and output schemas
 C->>M: call_tool with bearer
 M->>S: validated arguments and principal
 S-->>M: typed result or domain error
 M-->>C: structuredContent or isError
```

## Authentication

```mermaid
flowchart LR
 Signup --> Password[scrypt]
 Login --> Password --> Session
 Eval[Fresh eval profile] --> Session
 Session --> Digest[Store token digest]
 Session --> Browser[HttpOnly cookie]
 Session --> Bearer[Eval bearer]
 Browser --> Resolve[Resolve user and expiry]
 Bearer --> Resolve --> Owner[Owner scoped state]
```

## Constraint extraction

```mermaid
flowchart LR
 Text --> Units[Money time quantity rating]
 Text --> Aliases[Diet and allergy aliases]
 Text --> Terms[Dish venue exclusions]
 Units --> Intent[ParsedIntent]
 Aliases --> Intent
 Terms --> Intent --> Filter[Hard eligibility]
 Filter --> Rank[Rank survivors]
```

Allergen aliases enter the session policy before tool selection. A listed allergen in unfamiliar wording defaults to an exclusion, except explicit food names such as egg biryani when no conflicting warning is detected. This intentionally favors false exclusions over a risky suggestion. Unknown medical restrictions can require clarification. Neither language rules nor model extraction can certify the absence of ingredients or kitchen cross-contact.

When configured, Gemini has one planning function. It proposes dishes, quantities, constraints and clarification needs. The server merges restrictions conservatively, keeps the stricter deadline and never accepts approval from a model response. Provider failures are reported separately. The offline contract test uses a simulated response and a 503. No model credentials are included.

The meal classifier separates desserts, breakfast, snacks, salads and main dishes. Rankings use food terms, ratings, ETA, price, history, spice and meal context. Chat ranking gives no fixed cuisine bonus. Time-of-day suggestions are separate UI prompts. An unconstrained swap favors the same dish, then related dishes from the same category. An explicit replacement can change categories.

### Multi-item checkout

The chat parser separates up to four distinct lines. It enumerates combinations within each eligible restaurant and checks the remaining total, including quantities. The search bound is four lines and the dataset has 25 dishes per restaurant. Unsupported combinations leave the cart unchanged. The client sends the first line in the original MCP arguments and the remaining lines in optional additional_items. The server holds the same owner transaction throughout. Any bad line rolls back all lines and the normal preview and approval stages still apply.

## Confirmation

```mermaid
flowchart TD
 Cart --> Preview[Snapshot and five minute ID]
 Preview --> Edit[Cart or profile changed] --> Reject
 Preview --> Validate{Owner ID expiry revision address total and restrictions match?}
 Validate -->|no| Reject
 Validate -->|yes| Gate[Value check] --> Commit[Insert order and consume preview together]
```

## High value

```mermaid
sequenceDiagram
 participant U as User
 participant G as Genie
 participant S as Commerce
 G-->>U: Preview
 U->>G: yes
 G->>S: place_order with first ID
 alt Above INR 2000
 S-->>G: Replacement ID without order
 G-->>U: Ask again
 U->>G: yes
 G->>S: place_order with replacement
 end
 S-->>G: Order snapshot
```

## Tracking

```mermaid
stateDiagram-v2
 PLACED --> ACCEPTED
 ACCEPTED --> PREPARING
 PREPARING --> OUT_FOR_DELIVERY
 OUT_FOR_DELIVERY --> DELIVERED
 PLACED --> CANCELLED
```

Status derives from elapsed time since creation. SSE periodically sends snapshots and reconnects. No background queue is required. The diagram shows the happy path and an early cancellation.

## Group checkout

```mermaid
flowchart LR
 Host --> Invite[Expiring link]
 Invite --> Guest --> Validate[Host and supplied guest restrictions]
 Validate --> Shared[Host cart transaction]
 Shared --> Revoke[Invalidate old preview]
 Host --> Review[New preview] --> Approval[Host approval]
```

## Action and selection rules

The deterministic parser detects an explicit prohibition before asking a model to plan. A decline clears pending approval and the chat adapter blocks mutations from that intent. A simultaneous allergy disclosure can still tighten the safety policy and remove incompatible lines. The model has no mechanism for granting checkout approval.

Disjunctions between dish names return selectable, independently filtered options. A conjunction or a comma-separated basket must match every requested food at one open restaurant. If any line has no match, the cart stays unchanged. For complex combinations of alternatives and quantities, ask for one choice at a time.

Food labels and cuisine names are separate from unsupported ingredient restrictions. The app conservatively excludes dairy when a user requests avoidance of lactose, whey or casein. It cannot certify a specific ingredient or kitchen practices. A clarification never generates an order preview.

## Conversational permissions

The intent parser classifies authority before resolving a dish. The chat tool wrapper checks the operation again before dispatch. A recognized price question reads the authenticated cart snapshot, identifies a unique line and computes a hypothetical total from its unit price. Unknown items and ambiguous references trigger a question. A quote does not issue a new confirmation. The browser clears the active confirmation when a response lacks one. An existing external MCP preview follows the usual server expiry and revision rules.

For a proposed restaurant switch the first approval authorizes the replacement. Genie then presents a new checkout preview. Ordering requires a separate approval. Each alternative retains its own quantity. A single recent personal edit can be reversed with add_to_cart using mode and dish_id both set to "undo". The server checks the owner's current revision, rejects shared sessions and expires the snapshot after 300 seconds. Restoring a cart invalidates its pending checkout. Order placement clears the snapshot.
