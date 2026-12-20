# PipTheCat — project guide for Codex

## Project vision

PipTheCat is a persistent artificial life simulation inspired by Pino the
autonomous AI bird. Pip is a young calico kitten living independently in a
cosy, 2D pixel-art world. The project explores cognitive and emotional
development, independent interests, learning, and emergent behaviour over
Pip's lifetime.

The owner wants to raise Pip through environmental influences, experiences,
teaching, encouragement, and companionship. The owner is particularly
interested in encouraging gaming and game development through exposure to
games, creative tools, and opportunities to practise. Pip must be free to
develop other interests, lose interest in a hobby, and pursue her own goals.
Gaming and game development must never be hardcoded as preferred outcomes.

The simulation should foster continuity of identity, preferences, memories,
skills, relationships, emotional state, and development across sessions.

## Core design principles

- Cognitive evolution occurs through bounded changes to learned state,
  knowledge, skills, preferences, and behavioural strategies. Do not allow
  unrestricted modification of Pip's implementation or runtime permissions.
- Maintain persistent episodic memories (experiences), semantic memories
  (learned knowledge), and emotional memories (affective associations).
- Personality should evolve gradually through experience. Initial traits are
  starting conditions, not fixed lifelong behaviour.
- Model intrinsic motivation, curiosity, exploration, play, and mastery.
  Allow autonomous goal formation and competing motivations.
- Experiences, observation, teaching, and the outcomes of actions should
  influence learning and future decisions.
- Model short-lived emotions, emotional decay, and slower long-term mood.
  Biological, social, and environmental circumstances should affect emotion.
- Keep the simulation running independently of the language model or graphical
  client. Needs, world time, emotions, decisions, and persistence must work
  without Ollama or an active user session.
- Minimise model inference. Use conventional simulation and AI algorithms for
  frequent decisions and reserve inference for selected higher-level tasks.
- Preserve existing save data and Pip's lifetime history throughout development.

## Technology and constraints

- Python simulation backend, with ordinary Python data structures and
  algorithms where sufficient.
- Godot 4 and GDScript for the eventual interactive graphical client.
- FastAPI and WebSockets for exposing the simulation to clients and the
  developer dashboard.
- JSON for simulation snapshots; SQLite for persistent episodic, semantic, and emotional memory.
- Local Ollama model: `qwen3:4b-instruct-2507-q4_K_M`.
- Utility AI for selecting goals and actions; GOAP (Goal-Oriented Action
  Planning) for multi-step action planning.
- Eventual deployment using Docker on a Linux VPS within a £25/month hosting
  budget. Design the simulation to remain useful with limited CPU, memory,
  and inference availability.
- Development takes place on Windows with PowerShell, a Ryzen 5 3600X,
  32 GB DDR4 RAM, and an NVIDIA RTX 3060 Ti.

## World and interaction

- Pip is a young calico kitten, initially living in a cottage with a garden.
  Expand the explorable world as the simulation matures.
- The intended production time multiplier is 6x: six simulated seconds per
  real second, or four real hours per simulated day. Development may use
  explicitly configured faster settings for testing.
- The world has day/night cycles, seasons, and eventually weather.
- The owner will visit as a physically controllable human character, interacting
  with Pip and the environment.
- Pip should eventually have access to games, creative tools, and a sandboxed
  game development environment, with opportunities to learn and choose how to
  spend time.
- Pip should eventually initiate email communication independently through a
  deliberately scoped communication interface.

## Architecture

The Python backend is authoritative for the world and Pip's state. Keep the
simulation independent of presentation, network transport, and language-model
availability. Prefer small, cohesive modules with explicit inputs and outputs.

### Existing repository structure

| Path | Current responsibility or intended use |
| --- | --- |
| `server/main.py` | Terminal monitor and simulation loop; ticks, display, autosave, shutdown. |
| `server/core/config.py` | Paths, timing, calendar, identity, and biological settings. |
| `server/core/clock.py` | World clock, season, year, day, hour, and day/night period. |
| `server/core/creature.py` | Pip's identity, age, biological state, activity, location, and cognitive state. |
| `server/core/persistence.py` | JSON snapshot loading and saving. |
| `server/core/session_lock.py` | Cross-platform single-writer lock for the lifetime save. |
| `server/cognition/emotions.py` | Emotion values, decay, physical influences, mood, and descriptions. |
| `server/cognition/personality.py` | Initial personality traits and bounded trait updates for future learning. |
| `server/intelligence/model_test.py` | Manually invoked local Ollama reflection smoke test using read-only save and memory context. |
| `server/intelligence/settings.py` | Optional model, endpoint, timeout, and reflection scheduling configuration. |
| `server/intelligence/ollama_client.py` | Standard-library HTTP adapter for the Ollama chat API and structured output. |
| `server/intelligence/reflection.py` | Bounded state snapshots, relevant memory retrieval, prompts, and validated reflection results. |
| `server/intelligence/scheduler.py` | Non-blocking reflection worker, time throttles, retry backoff, and main-thread result application. |
| `server/intelligence/state.py` | Persistent reflections, request checkpoint, temporary suggestion, follow-up intention, and actual intention outcomes. |
| `server/behaviour/utility.py` | Scores available goals using biological urgency, emotions, and personality. |
| `server/behaviour/goap.py` | Reusable symbolic GOAP action definitions and least-cost planner. |
| `server/behaviour/domain.py` | Cottage world facts, goal conditions, and executable action bindings. |
| `server/behaviour/controller.py` | Plans, validates, replans, and executes committed actions while advancing physiology. |
| `server/behaviour/state.py` | Persistent goal, destination, queued action IDs, remaining step time, and room visitation counts. |
| `server/memory/state.py` | Active experience, pending memory events, and snapshot outbox types. |
| `server/memory/recorder.py` | Records actual action outcomes, observations, and emotional changes. |
| `server/memory/store.py` | Versioned SQLite storage, transactional event ingestion, and memory retrieval. |
| `server/learning/state.py` | Persistent activity/context preferences, skills, practice, semantic recall, teaching offers, and cursors. |
| `server/learning/engine.py` | Consolidates memory into preference, personality, skill, and semantic knowledge changes; imports teaching offers. |
| `server/learning/skills.py` | Skill performance, difficulty, practice and observation evidence, and bounded progression. |
| `server/learning/__main__.py` | Owner-facing command for offering an optional demonstration. |
| `server/world/cottage.py` | Initial cottage room graph, food, water, bed, toy and puzzle locations, and shortest-route search. |
| `server/communication/` | Future communication services. |
| `client/` | Future Godot project. |
| `server/dashboard/app.py` | FastAPI application, live WebSocket stream, read-only memory/history endpoints, local developer controls, and simulation lifecycle. |
| `server/dashboard/state.py` | Detached telemetry snapshots, bounded metric history, and sampled activity timeline. |
| `server/dashboard/telemetry.py` | Persistent checkpointed biological and mood samples for historical charts. |
| `server/core/runtime_controls.py` | Thread-safe simulation pause, speed and checkpoint requests. |
| `server/dashboard/__main__.py` | Dashboard entry point, isolated save selection, and optional authenticated remote sharing. |
| `server/dashboard/sharing.py` | Secret viewer links, protected-backend verification, and temporary Cloudflare Tunnel lifecycle. |
| `.github/workflows/pages.yml` | Static-only GitHub Pages viewer deployment workflow. |
| `dashboard/` | Browser interface (HTML, CSS, and plain JavaScript). |
| `assets/`, `docs/`, `tests/` | Project assets, documentation, and automated tests. |
| `data/pip.json` | Pip's existing persistent save, ignored by Git. |
| `data/pip.memory.sqlite3` | SQLite lifetime memory database, created by the simulation and ignored by Git. |
| `requirements.txt` | Pinned backend, model, and developer dependencies. |

The future package responsibilities above are architectural directions. Extend
them when the relevant phase requires implementation.

### Simulation and behaviour

Currently the main loop uses a monotonic clock and measures elapsed real
seconds. The world clock converts real seconds to simulated seconds internally.
During normal execution `BehaviourController.advance()` receives the same
simulated duration and calls `Creature.update()` for physiology and emotion at
action boundaries. The creature update remains usable for isolated tests.
Keep these units explicit to prevent double scaling.

As development progresses:

1. Advance authoritative world time, environmental state, and biological needs.
2. Update emotions and mood, considering needs, actions, and circumstances.
3. Evaluate available goals and actions using motivation, traits, learned
   preferences, memories, and world state. Utility AI should score the
   alternatives, with GOAP planning multi-step goals when necessary.
4. Execute actions through valid world interactions with preconditions and
   effects. Record relevant outcomes for learning, memory, and emotions.
5. Persist state and publish snapshots/events to the monitor or clients.

Treat these as proposed subsystem boundaries, not a requirement to implement
every subsystem at once. Keep actions and decisions inspectable for debugging.
Avoid resetting traits, memories, or preferences when a new session starts.

For advanced LLM integration, use bounded contextual inputs, validated outputs,
and asynchronous or otherwise non-blocking inference. The simulation retains
authority over decisions, state transitions, and permissions. Handle unavailable
models, timeouts, and invalid responses without stopping Pip's world.

## Persistence and compatibility

- The current version-1 JSON snapshot contains `version`, `clock`, and
  `creature`. The clock stores total simulated seconds. The creature stores
  identity, age in simulated seconds, biological state, sleeping flag,
  activity, and location, plus nested personality, emotions, behaviour, and
  memory outbox/active experience, learning state, and reflection state in
  new saves.
- The existing save predates Phase 3 and lacks personality and emotions.
  `load_state()` supplies dataclass defaults for these missing fields and for
  behaviour state missing from Phase 2 and Phase 3 saves and memory state
  missing from pre-Phase 5 saves, learning state missing from pre-Phase 6
  saves, and reflection state missing from pre-Phase 7 saves. Preserve
  this compatibility and preserve all existing biological and lifetime values.
- `save_state()` currently writes a same-directory temporary file and replaces
  the previous snapshot. Build further durability and migration support on
  that approach as the schema evolves.
- Make schema changes backward compatible through explicit defaults and
  versioned migrations as appropriate. Avoid silently discarding old saves or
  regenerating Pip when encountering corrupt or incompatible data.
- Use temporary paths, copies, or fixtures for automated tests and experiments.
  Never use a live lifetime save as a disposable test fixture. Preserve backups
  before migrations and verify that saved state can be reloaded.
- Keep personal saves, future memory databases, configuration secrets, and
  generated development artefacts out of version control.
- The SQLite database stores committed lifetime memories. Its path is derived
  from the snapshot (`pip.json` becomes `pip.memory.sqlite3`), so temporary
  test saves automatically use an isolated database.
- Checkpoint consistency uses an outbox. Record experiences into the in-memory
  outbox during action execution; atomically save the JSON snapshot with
  pending events and any active experience first, then commit the pending
  events and their derived memories in one SQLite transaction. Clear the
  in-memory outbox only after commit. On startup replay the already saved
  outbox. The event UUID primary key prevents duplicate episodes and aggregate
  updates after a crash between the two writes. A failed SQLite write leaves
  the outbox available for retry while the simulation continues.
- Learning consolidation reads committed episodes in SQLite insertion order.
  The JSON snapshot stores the processed row sequence and last event UUID with
  preference and personality changes. A checkpoint that learns new events
  saves the updated state and cursor together after committing SQLite memory.
  A restart before that second snapshot safely replays learning from the
  previous cursor. A mismatched cursor/database is reported and pauses
  learning until the matching data is restored; simulation continues.
- Back up the snapshot and its associated SQLite database together to preserve
  both lifetime memories and the latest simulation state. Do not discard the
  outbox or reset the database when extending the memory schema.

## Development workflow

The owner is an experienced programmer familiar with Unreal, Unity, and Godot.
Collaborate step by step, explaining important architectural decisions and
tradeoffs at a technical level appropriate to that experience.

- Inspect existing code and current save schema before changing behaviour.
- Implement agreed changes directly in the repository, reusing existing
  modules and keeping related changes small and maintainable.
- Prefer standard-library solutions and existing dependencies. Introduce a
  dependency only when it materially improves the design.
- Write and run automated tests for implemented behaviour. Include deterministic
  simulated-time tests, state transitions, boundary conditions, persistence
  round trips, and compatibility with older saves as relevant. Isolate external
  model calls from normal tests.
- Use dependency injection or temporary overrides for external resources when
  needed in tests. Where randomness is useful, allow deterministic testing.
- Continue work in roadmap order unless the owner agrees to a different
  priority or a dependency needs addressing first.
- Report completed work, test results, outstanding issues, and the next
  practical step. Keep this guide's implementation status current as phases
  progress.

### Local commands

Run from the repository root in PowerShell. The normal simulation entry
point is:

```powershell
.\.venv\Scripts\python.exe -m server.main
```

This command loads and periodically saves the real `data/pip.json`, including
on normal shutdown with Ctrl+C. Use an isolated save when testing.

The default simulation speed is 6x, matching the intended production speed.
Set an explicit time multiplier for accelerated development as needed; this
still uses the configured save path. The developer dashboard also allows
changing speed within the current session.

```powershell
$env:PIP_TIME_MULTIPLIER = "360"
.\.venv\Scripts\python.exe -m server.main
Remove-Item Env:PIP_TIME_MULTIPLIER
```

Run the automated suite using the Python standard library; the tests do not
need Ollama or third-party packages:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Pytest and Ruff are also listed in requirements and can be used once installed:

```powershell
.\.venv\Scripts\python.exe -m pytest tests
.\.venv\Scripts\python.exe -m ruff check server tests
```

To invoke the optional live Ollama smoke test with the configured model
available locally:

```powershell
.\.venv\Scripts\python.exe -m server.intelligence.model_test
```

The live inference smoke test is separate from deterministic tests.

## Development roadmap and status

Status based on repository inspection on 20 December 2026. Update this section
as phases advance.

| Phase | Objective | Status |
| --- | --- | --- |
| 1 | Environment setup | Initial package layout and dependency list exist; owner previously verified local Ollama. Local virtual environment needs dependency verification. |
| 2 | Biological simulation and world clock | Complete; tested biological rates, sleep/wake transitions, large elapsed intervals, calendar boundaries, and configurable simulation speed (6x production target). |
| 3 | Emotional engine and personality | Complete; emotion decay, sleep recovery, physical influences, need relief, mood, bounded personality updates, persistence, monitoring, and automated tests implemented. |
| 4 | Autonomous decision-making and Utility AI | Complete; Utility AI, generic least-cost GOAP, declarative cottage actions, autonomous execution, dynamic replanning, persistent action progress, and multi-day tests implemented. |
| 5 | Persistent memory | Initial implementation complete; episodic, semantic, and emotional memory, SQLite retrieval, action integration, crash-safe checkpoint replay, and monitoring implemented. Contextual recall/consolidation can be built on this foundation. |
| 6 | Cognitive evolution and learning | Complete for the initial world; preference and personality learning, performance-based skills, contextual recall, discovery, optional teaching demonstrations, mastery-driven goals, and checkpoint recovery implemented. Expand with future world activities and social interaction. |
| 7 | Advanced LLM integration | Complete for the initial world; asynchronous contextual reflections, ranked episodic recall, structured outputs, optional immediate suggestions and persistent follow-up intentions, outcome tracking, failure recovery, and live local-model verification implemented. |
| 8 | Live developer dashboard | Complete; live overview, cognition, memory browser, FastAPI, WebSocket snapshots, persistent trend history, local owner controls, teaching offers, single-writer protection, and link-authenticated viewer sharing implemented. GitHub Pages deployment awaits owner push/setup. |
| 9 | Godot pixel-art environment | Pending; build cottage, garden, and world presentation. |
| 10 | Human player interaction | Pending; owner controls a character who can visit and interact. |
| 11 | Hobbies and game development tools | Pending; provide opportunities for independent exploration and creative learning. |
| 12 | Email communication | Pending; enable Pip to initiate messages through an appropriate interface. |
| 13 | VPS deployment | Pending; Docker and Linux deployment within the hosting budget. |

### Current implementation and next step

Phase 3 is complete. The simulation now updates emotions and mood during
both awake and sleeping intervals, and uses exponential decay to keep decay
rates consistent across tick sizes. Affection, loneliness, and confidence
have slower baseline relaxation. Eating and drinking reward actual relief
through happiness, satisfaction, stress, and frustration. Personality traits
are independently stored per creature and can be adjusted through
`Personality.change()` within 0 to 1; emotional changes are bounded to 0 to 100.
Phase 6 implements gradual experience-driven changes to the traits relevant
to current leisure activities.

The terminal shows all eleven emotions, mood, and twelve personality traits.
The default multiplier is 6x. The `PIP_TIME_MULTIPLIER` environment variable
overrides this setting. Long simulation updates
are processed in at most 60 simulated-second steps to account for sleep/wake
transitions and biological/emotional processing during delayed updates.

Existing version-1 saves remain compatible. The loader rejects unsupported
versions and snapshots containing non-finite numbers cannot replace a
previous save. The simulation saves normally on Ctrl+C, and unexpected
runtime errors propagate without overwriting the last successful snapshot.

The standard-library test suite covers calendar boundaries, elapsed time,
biological rates, sleep and mood, emotional responses and decay, personality,
legacy and current persistence, failed saves, and the main loop. Tests run
against isolated temporary save files.

### Phase 4 implementation

Autonomous behaviour using Utility AI and generalised GOAP is implemented. The normal terminal
loop now uses the Utility AI controller. Pip can choose eating, drinking,
sleeping, playing, exploring, or looking around without an LLM. The initial
cottage connects the bedroom, living room, kitchen, and garden. Food and
water are renewable resources in the kitchen, the bed is in the bedroom,
and a toy is in the living room. This is a deliberately small world model
until the full environment and resource systems are implemented.

- Utility scores increase quadratically with biological urgency and reflect
  intrinsic curiosity, openness, playfulness, boredom, and energy for
  leisure. Scores are deterministic and inspectable in the terminal.
- The highest-scoring available goal is selected at action boundaries. The
  controller commits to travel and timed actions, validates resource
  availability, and applies effects only when an action finishes.
- The generic GOAP planner uses uniform-cost search over symbolic facts.
  An action declares its preconditions, effects, and non-negative cost.
  A goal is a set of facts that must all hold. The planner returns the
  least-cost action sequence, supports multiple prerequisite interactions,
  detects unreachable goals, and limits search expansions. Planning does
  not mutate Pip or the world.
- The cottage domain binds those symbolic actions to actual timed movement,
  eating, drinking, sleeping, playing, exploration, and idle execution.
  Each room traversal takes one simulated minute. Goal completion includes
  the interaction's location so exploration occurs at the selected target.
  Exploration prefers less visited rooms and avoids immediate backtracking
  when possible.
- The controller validates the remaining plan against live facts and
  available actions before advancing each awake interval. Invalid steps
  trigger replanning toward the committed goal; unavailable goals lead
  to considering the next ranked goal. Changed movement or interaction
  steps restart, while unchanged in-progress steps retain their elapsed
  time. Sleep completion is driven by the existing biological wake threshold.
- Playing and exploring reduce boredom; exploration also satisfies curiosity.
  Emotional rewards scale with actual relief to reduce repetitive reward
  saturation. Biological exhaustion can interrupt unfinished activity.
- Goal, destination, queued action IDs, remaining step time, previous
  location, and visit counts persist in the version-1 snapshot. Old saves
  receive defaults. The controller reconstructs missing legacy plans and
  preserves matching in-progress travel or interaction time.
- The terminal displays the current goal, destination, current step time,
  remaining action sequence, and available utility scores.
- Generic planner tests verify a multi-stage key/unlock/enter/acquire/return/
  repair sequence, lower-cost alternative plans, multiple goal conditions,
  missing and false facts, stable ties, cycles, unreachable goals, and
  bounded search. Integration tests verify persistent plans, blocked routes,
  resource changes, and cancellation without applying incomplete action
  effects. The existing multi-day behaviour tests remain in place.

### Phase 5 implementation

The initial persistent memory system is implemented and connected to the
normal terminal simulation. SQLite uses the Python standard library and
a versioned schema. It creates the associated memory database when the
simulation starts. It learns from real post-integration experiences without
inventing memories for events before Phase 5.

- Episodic memories record completed eating, drinking, sleep, play,
  exploration, first recorded arrivals, and interrupted actions. Each
  episode includes a UUID, action, goal, outcome, location, summary, start
  and finish age, simulated world timestamp, emotional and biological
  state before/after, importance, and measured emotional valence. Idle
  activity and repeated routine walks are filtered to avoid excessive noise.
- Semantic memory stores observations supported by completed experiences,
  including visited locations and the location of resources used. Repeated
  observations increment evidence; conflicting resource locations remain
  historical observations and latest-fact retrieval uses simulated time.
  Interrupted actions and unplanned sleep do not teach fictitious resource
  locations.
- Emotional memory aggregates experienced valence for an action/location
  pair with evidence counts and last observation time. Valence is derived
  from observed positive and negative emotional changes. New episodes also
  capture immediate action-effect valence separately from the net change
  over the activity, allowing learning to distinguish passive decay from
  the benefits or drawbacks of the action.
- The recorder captures state at action start and records outcomes after
  real execution. Active experiences persist across saves and can finish
  after a restart.
- `MemoryStore.episodes()` supports recent or high-importance retrieval and
  filters for action, location, and outcome. `facts()`, `latest_fact()`,
  `associations()`, and `stats()` expose semantic and emotional evidence.
  Queries use parameterised SQLite statements and normal tests never require
  an LLM.
- The terminal shows the number of stored episodes, facts, associations,
  pending experiences, and the last committed memory. SQLite failures are
  visible and the saved outbox is retried on subsequent checkpoints.
- Tests cover all experience types, resource observations, active-experience
  restoration, transactional rollback, duplicate replay, historical facts,
  emotional aggregates, unsupported schema handling, and normal and failed
  terminal memory checkpoints. A seven-day copied-save simulation recorded
  261 episodes, eight semantic facts, and eight emotional associations,
  with restart/replay verification.

### Phase 6 implementation

Memory-driven learning is now integrated into the normal simulation. It
runs after committed memory replay at startup and at autosave/shutdown
checkpoints. The engine processes up to 256 committed episodes per pass in
SQLite insertion order, with a persistent cursor. This supports older
memories and bounds consolidation work per checkpoint.

- New episodic memories retain the immediate emotional change from an action's
  real executed effects in addition to the original whole-experience valence.
  This prevents passive emotional decay while an activity is underway from
  being interpreted directly as dislike. For legacy completed leisure
  episodes, the learner estimates a passive baseline by replaying the recorded
  starting needs and emotions for the recorded duration using current
  personality and simulation rules. Older estimates count at half weight.
  Original memory records remain intact.
- Completed discretionary activities produce evidence for both an activity
  preference and a location-specific contextual preference. Preferences
  begin neutral, remain within -1 to 1, and are updated by a weighted moving
  average of the measured reward. Recent evidence can reverse an acquired
  interest. Unfinished actions, biological necessities, movement, and idle
  periods do not train leisure preferences.
- Discretionary attempts accumulate practice time and successful completions.
  Actual skill evidence drives proficiency separately from mere elapsed time.
  Coordination, navigation, and problem-solving begin at zero proficiency and
  develop through genuine practice and observation.
- Exploration feedback gradually adjusts curiosity and openness; playing
  feedback gradually adjusts playfulness; puzzle feedback gradually adjusts
  persistence and patience. Trait changes use the existing
  bounded personality update API, with at most 0.0015 per event and half
  weighting for historical estimates. Other traits await relevant experiences.
- Utility AI incorporates bounded activity and contextual preferences into
  leisure scores, with a cap of 60. A mastery motive favours enjoyed activities
  that still offer skill development. Exploration considers any reachable
  room, balancing novelty, learned location preferences, travel cost, and
  avoiding immediate backtracking. Hunger, thirst, and sleep retain their
  existing physiological utility scores.
- The cottage now includes a physical puzzle in the living room, an opportunity
  that becomes available after Pip visits or remembers its location. Puzzle
  difficulty adapts to problem-solving proficiency. Actual performance depends
  on proficiency, energy, and stress; attempts can succeed or fail, providing
  meaningful emotional and skill feedback. Successful practice improves
  proficiency gradually and failed attempts can still teach. Skill gains
  diminish toward mastery. Coordination and navigation improve task duration;
  navigation also improves movement speed.
- Pip records observations of resources encountered during travel and
  exploration. The learner maintains the freshest semantic location evidence,
  recovering it from SQLite for older learning snapshots. The world remains
  authoritative for resource availability and GOAP validates current facts.
- Optional owner demonstrations are queued in SQLite, imported with a durable
  sequence cursor, and offered as Utility AI goals. Pip chooses whether and
  when to observe a demonstration using curiosity, openness, energy, and
  skill gap. A five-minute observed demonstration supplies lower-strength
  skill evidence and a semantic observation, without directly imposing an
  activity preference. Unchosen offers persist and completed demonstrations
  are consumed once.
- The SQLite schema is now version 2. Existing version-1 memory databases
  receive an automatic separate SQLite backup before an additive migration
  introduces the teaching-offer table. Existing episodes and aggregate
  memories are retained.
- The terminal shows the number of processed memories, learned preference
  values, evidence counts, accumulated practice time, skill proficiency,
  attempts/successes, and offered demonstrations. Database/cursor
  mismatch pauses consolidation and reports the issue.
- Deterministic tests cover positive and negative feedback, reversal of
  interests, separation of passive decay, older memory payloads, personality
  bounds, location preference, survival prioritisation, checkpoint restart,
  bounded batches, and mismatched memory databases.

A copied-save evaluation of Pip's 22 historical episodes yielded preliminary
preferences of +0.067 for exploration and +0.026 for play. After seven simulated
days with learning enabled, 323 episodes had been processed once, exploration
was +0.170 and play +0.081, and curiosity, openness, and playfulness developed
gradually. The live data was preserved.

### Offer Pip a demonstration

Restart any previous version of the simulation before using the Phase 6
teaching command. In another PowerShell window rooted in the project:

```powershell
.\.venv\Scripts\python.exe -m server.learning puzzle
.\.venv\Scripts\python.exe -m server.learning play
.\.venv\Scripts\python.exe -m server.learning explore --location Garden
```

The command creates an optional teaching opportunity in the memory database;
it does not edit Pip's JSON snapshot. The running simulation imports offers
at the next checkpoint. Pip may observe when her competing goals permit.
The command supports the currently implemented skills, with new teaching
activities added as the simulation gains new opportunities.

A second seven-day copied-save evaluation used all three demonstration types.
Pip accepted them autonomously, learned from 326 total episodes exactly once,
and reached approximately 55.8% coordination, 25.5% navigation and 17.3%
problem-solving proficiency while continuing to care for her biological
needs. The database migration, restart, and replay were checked against
isolated copies of her existing data.

### Phase 7 implementation

Advanced LLM integration connects optional contextual
reflections to Pip's normal simulation. The current local model is
`qwen3:4b-instruct-2507-q4_K_M`, installed and verified through Ollama.
The HTTP adapter uses the Python standard library and the local chat API
with a JSON schema. See [Ollama chat API](https://docs.ollama.com/api/chat)
and [structured outputs](https://docs.ollama.com/capabilities/structured-outputs).

- The simulation captures a small immutable context snapshot containing current
  world time, location, activity, goal, needs, emotions, traits, learned
  preferences, skills, semantic facts, and available leisure opportunities.
  A worker retrieves a bounded candidate pool of recent, important, relevant,
  failed, and previously referenced episodic memories from SQLite in read-only
  mode, with pending memories as fallback. Every query respects the captured
  context's simulated timestamp so later experiences cannot leak into an
  earlier reflection. Ranking balances recency, relevance to the current or
  possible activity and location, importance, emotional effect, and continuity.
  Selection favours a mix of activity types and supplies at most eight episodes
  with actual outcomes and skill feedback.
- The model returns a short first-person reflection, an optional immediate
  leisure goal reference, an optional longer-term follow-up intention, and up
  to three supplied memory references.
  Independent application-side validation rejects malformed responses,
  unknown goals or memories, control characters, and excessive text.
  Reflections are generated interpretations of the context; factual episode
  and semantic learning records continue to come from actual experience.
- Utility AI and GOAP retain authority. A validated suggestion can add at
  most three points to one still-available leisure goal, subject to the
  existing 60-point cap, and is consumed if that goal is selected. Biological
  scores and an already committed action remain independent. A suggestion
  expires four simulated hours after its context timestamp or is discarded
  if its opportunity is no longer available when the response arrives.
- A follow-up intention is a separate low-priority goal formed from a known,
  reachable room or an available play/puzzle activity. It can remain active for
  up to 24 simulated hours from the captured context and adds at most two utility
  points (three maximum when combined with an immediate suggestion). Remembered
  exploration destinations can become additional candidate goals even when
  they were not the current highest-ranked room. The existing GOAP planner
  determines the valid action sequence. A new reflection cannot overwrite a
  valid existing intention. Completion or failure is recorded only after
  actual execution; unavailable and expired intentions are retired. Intention
  outcomes retain the original memory references. At accelerated speed an
  immediate suggestion can expire before a response arrives while a still
  relevant follow-up intention remains usable.
- Inference runs in a daemon worker, with at most one job in flight. The
  simulation thread polls for finished responses and applies state changes.
  The scheduler requests reflection at most once per two simulated hours
  and imposes at least 60 real seconds between requests after completion,
  preventing excessive inference at accelerated simulation speeds.
  Network/model errors and invalid responses trigger bounded backoff.
  Shutdown does not wait for an outstanding model request.
- Up to ten recent reflections, their contextual timestamps and referenced
  episode IDs, a reflection count, last request age, and any temporary
  suggestion are saved in JSON, together with any active follow-up intention
  and the ten most recent intention outcomes. Existing saves initialise this
  state. The normal terminal monitor shows model status, the latest reflection,
  its context time, active suggestions/intentions, and the latest intention
  outcome.
- Deterministic tests exercise context snapshots, read-only retrieval,
  structured response validation, HTTP errors, single-flight scheduling,
  cooldowns, stale suggestions, bounded utility influence, persistence,
  and the normal simulation both with successful and failed inference.
  Additional tests cover time-bounded, diverse recall, grounded follow-up
  candidates, persistent intentions, actual completion/failure, retirement,
  and the separation of short-lived suggestions from longer-term intentions.
  A live local smoke test returned a reflection using three memories and a
  follow-up intention to explore the bedroom in 4.80 seconds. Live smoke
  tests do not edit the save or memory database.

### Reflection configuration

The simulation enables optional reflection by default. Restart the simulation
to activate Phase 7. The following PowerShell environment variables may be
set before running it:

| Variable | Default | Meaning |
| --- | --- | --- |
| `PIP_LLM_ENABLED` | 1 | Set to 0 to run with no model inference. |
| `PIP_OLLAMA_MODEL` | qwen3:4b-instruct-2507-q4_K_M | Installed Ollama model. |
| `PIP_OLLAMA_URL` | http://127.0.0.1:11434 | Local Ollama server address. |
| `PIP_REFLECTION_INTERVAL` | 7200 | Simulated seconds between eligible reflections. |
| `PIP_LLM_MIN_REAL_INTERVAL` | 60 | Real-second cooldown after each response. |
| `PIP_OLLAMA_TIMEOUT` | 45 | HTTP socket timeout in seconds. |
| `PIP_INTENTION_LIFETIME` | 86400 | Maximum simulated seconds from a reflection's context for its follow-up intention. |

At an accelerated 1440x development speed a response may arrive several
simulated hours later. The reflection remains timestamped to its original
context, while stale immediate goal suggestions are discarded and a still
valid longer-term intention may be considered. No model inference is required
for the continuous simulation.

### Phase 8 implementation

The live developer dashboard is implemented. It uses FastAPI, Uvicorn
and WebSockets with a plain HTML/CSS/JavaScript frontend. The installed
versions match the relevant pins in `requirements.txt`. The original
terminal entry point remains available.

The dashboard command runs the authoritative existing simulation loop on a
worker thread. The FastAPI lifecycle starts and stops that worker and performs
a final normal checkpoint on shutdown. The simulation publishes detached
read-only telemetry snapshots to a thread-safe hub at tick boundaries. Clients
receive the latest snapshot every 250 ms through a same-origin WebSocket,
and the server maintains up to 180 one-second metric samples and 40 observed
activity transitions. Slow or disconnected browsers do not accumulate a queue
of simulation events. The single-writer file lock prevents the updated terminal
and dashboard entry points from simultaneously writing the same lifetime save.

- Overview shows world time/speed, identity, location, activity, biological
  needs, mood, trend charts, current goal and GOAP plan, utility scores,
  reflections, intentions, room resources, sampled activity history, and
  memory/learning counts.
- Cognition shows all emotional values, personality traits, learned
  preferences, skills and attempt/demonstration evidence, available teaching
  demonstrations, and recent reflections.
- Memories provides filters, importance sorting, pagination and selected
  episode details including biological and emotional changes, skill evidence,
  and observations. Semantic facts and emotional associations are retrieved
  from the associated SQLite database in read-only mode. The API also exposes
  individual memory details by event ID. Missing or unavailable databases
  produce visible errors without stopping the simulation.
- HTTP `/api/state` supplies the latest snapshot and `/ws` streams updates.
  The dashboard binds to localhost by default. Browser cross-origin WebSocket
  requests are rejected.
- The local owner link unlocks pause/resume, session time-speed adjustment,
  an immediate durable checkpoint request, and optional play, exploration,
  and puzzle demonstrations. The simulation consumes runtime controls at tick
  boundaries. Pausing freezes simulated time, biology, behaviour and reflection
  scheduling while real-time checkpointing continues. Teaching offers use the
  existing durable learning queue and Pip chooses whether to observe them.
- `server/dashboard/telemetry.py` stores sampled needs and mood in the ignored
  SQLite file adjacent to the selected save (`pip.telemetry.sqlite3` by default).
  Measurements are sampled about every 15 simulated minutes and written only
  after successful simulation checkpoints. The read-only `/api/history` route
  provides bounded chart data for up to 30 simulated days. The interface offers
  Live, 1-day, 7-day and 30-day ranges. Historical measurements begin with the
  first run of this version of the dashboard.
- Tests cover detached and bounded snapshots, locking, HTTP and WebSocket
  routes, memory filters/pagination, read-only access, unavailable memory,
  cross-origin rejection, and the real ASGI lifespan with graceful saving.
  A headless Edge browser run against an isolated copy verified live metrics,
  the memory browser and its 22 existing episodes, and the cognition view.

### Run the dashboard

Stop any previous simulation process before launching the dashboard, especially
an older version that predates the single-writer lock. Run from the repository
root:

```powershell
.\.venv\Scripts\python.exe -m server.dashboard
```

Open the local owner dashboard link printed in the terminal. The dashboard process runs Pip's
simulation and saves normal checkpoints. Ctrl+C stops it and saves her state.
Use `--port 8001` to select a different local port, or `--save <path>` to use
an explicitly isolated save; SQLite memory follows the selected save filename.
The `PIP_TIME_MULTIPLIER` and optional Ollama settings apply to the dashboard
simulation in the same way as the terminal entry point.

The currently installed dashboard requirements are FastAPI 0.168.3, Uvicorn
0.58.0, websockets 17.4, and httpx 0.29.0 (used by tests), plus their required
dependencies. On another environment use the project's requirements file or
install these relevant pinned packages. The normal full test command includes
the dashboard integration tests. On Windows, running these tests needs local
socket/event loop access; the restricted development sandbox required an
approved unsandboxed test command. The pinned Starlette/HTTPX TestClient
currently emits a deprecation warning recommending httpx2, but the tests pass.

### Share the dashboard with people who have a link

The owner chose link-based viewer access and will push repository changes
personally. No remote Git commit, push, Pages settings change, or live data
publication should be performed on their behalf unless they request it.

The GitHub Pages workflow packages only `dashboard/index.html`, the stylesheet,
and the JavaScript. It never copies Pip's saves, database, token, or backend
code into the Pages artifact. The static shell uses relative asset URLs and
can connect to a protected HTTPS backend supplied in the viewer link fragment.
The shell is publicly hostable, while live API and WebSocket data require the
individual share token contained in the link.

The repository is `AnxietyDev/PipTheCatAI` and the expected Pages URL is
`https://anxietydev.github.io/PipTheCatAI/`. To publish, the owner can commit
and push the sharing files through GitHub Desktop, then select **GitHub Actions**
in the repository's Settings > Pages > Source. Run **Publish Pip viewer** from
the Actions tab if the workflow did not deploy automatically. GitHub Pages must
be available for the repository's visibility and account plan. See
[GitHub Pages custom workflows](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages).

The signed Cloudflare `cloudflared.exe` release was installed in the ignored
`.tools/` directory on the development PC. Stop a previous simulation and run:

```powershell
.\.venv\Scripts\python.exe -m server.dashboard --share
```

This command generates separate random viewer and owner tokens for the session, binds the
authenticated backend to localhost, verifies that the server rejects requests
without the token and is running, then starts a temporary Cloudflare Quick
Tunnel using HTTP/2. It prints a local owner link immediately and the GitHub
Pages and direct viewer links after Cloudflare registers the tunnel. The direct viewer link works before Pages is published. Share
the full link only with intended viewers. The token is in the URL fragment
and is sent in an Authorization header for HTTP or the first WebSocket
authentication message, rather than in public site files or the WebSocket
query string. Remote API access is read-only. Keep the local owner link private;
developer endpoints require its separate owner token and local same-origin access.
The approved Pages origin is the
only additional cross-origin browser origin accepted. Closing the sharing
process stops the tunnel, and restarting generates a new token and temporary
hostname. Anyone with the full link can pass it on.

The sharing tests verified HTTP and WebSocket authentication, exact Pages
CORS, token fragments, rejection of an unprotected local origin, and the
actual browser with and without a token. A synthetic public tunnel test also
verified HTTP 401 for missing tokens, authenticated external HTTPS and
WebSocket access, and rejection of an incorrect WebSocket token. It used
the public DNS answer because Windows's local resolver could not resolve
the temporary hostname during the test. The owner can use the printed
local link without depending on public DNS.

The tunnel is for development and only works while Pip and the PC are
running. Production sharing can use a stable HTTPS address on the eventual VPS.
An existing HTTPS reverse proxy/tunnel can be supplied with
`--share --public-url https://your-backend.example`. Normal dashboard launches
without `--share` remain local-only. Do not tunnel an ordinary unprotected
dashboard. See [Cloudflare Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)
and [official downloads](https://developers.cloudflare.com/tunnel/downloads/).

Phase 8 is complete. Begin Phase 9 by creating a Godot 4 client that consumes
authoritative snapshots of the initial cottage and Pip's activity, followed by
pixel-art rooms, animated movement, and day/night presentation. Later phases
will extend the same API for the Godot client, human
interaction, creative tools, and new world opportunities. Pip's interests
should continue developing from experiences and learned preferences.

Remaining considerations:

- The cottage uses fixed resource locations and renewable supplies. Dynamic
  world objects and richer social/environmental interactions are future work.
- The clock resumes from saved simulated time. Define offline-time policy
  before deployment.
- Future persistence work should add explicit schema migrations, more
  comprehensive validation, and corrupt-save recovery as needed.
- The local virtual environment runs Python 3.12.10 and now includes the
  dashboard's pinned FastAPI, Uvicorn, WebSocket and HTTP testing dependencies.
  Its configuration references the previous project location. The core
  simulation and Ollama HTTP adapter remain usable without third-party
  packages; dashboard tests require the installed web dependencies.

### Initial audit (historical)

The initial audit confirmed a startup indentation error, a 360x time default,
and skipped emotional recovery while sleeping. Four of seven isolated checks
passed. These three defects were resolved during Phase 3 development, and
the automated suite replaced the ad hoc audit checks. Pip's existing save
was preserved.
