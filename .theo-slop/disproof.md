# Stage 2 independent disproof

Auditor commit `f0a1a580329fd53919e0a9d84123ad4d87d9655b`

**3 survived, 0 disproved, 1 vetoed**

The counts cover F1-F4 from audit.json. The separate performance proposals are assessed below. The pinned tree differs from the baseline only in Stage 1 reports. I used Python 3.12.14 and all 40 locked packages. The unchanged suite passed all 55 tests.

Keep every symbol in api-surface.before.txt, including Grance, PyqlatASGI, the type converters, SCALARS and grance.util.subr.identity. No downstream repositories were tested. Keep both direct and HTTP examples. The victim-sleep veto protects asyncio.sleep(0) in tests/test_asgi.py:22. It lets the async resolver suspend and has no timed delay. No sleep or test removal qualifies.

## Audit findings

### F1 (survived) A client rejects a valid omitted argument

`src/grance/grance.py:453`

With Item(n=4) as the resolver default, the server returned 4 for get and 9 for get(item:{n:9}). Both calls received Item instances. The printed field was `get(item: ItemInput!): Int!` and introspection returned null for defaultValue. I rebuilt the client schema with graphql.build_client_schema(graphql.introspection_from_schema(app.schema)). Validation of `{get}` then failed because item was required.

_operation passes the model instance directly to GraphQLArgument. The input constructor at grance.py:178 handles supplied objects. The enum field default in tests/test_types.py:50 covers a different path. Require a round trip preserving `{n: 4}`, client validation and model delivery for omitted and explicit inputs. Preserve the omission and null rules in README.md:63-66.


### F2 (vetoed) Rejecting replacement changes public registration behavior

`src/grance/grance.py:476`

Registering foo_bar then fooBar returned second for both query and mutation. Registering fooBar again on the query returned first while the mutation still returned second. The shared assignment replaces a field within one namespace. The conflict checks in tests/test_grance.py:216,263 concern two arguments in one signature. They establish no uniqueness rule across decorators.

Neither the documented converter behavior nor the in-tree callers establish that replacement is forbidden. A downstream caller can replace a resolver through the public decorators today. Raising on collisions would break that use. Preserve replacement, custom converters and separate operation namespaces.


### F3 (survived) The private subscription dictionary has no reader

`src/grance/grance.py:356`

The only source occurrence of _subscription is its allocation. The public subscription method raises immediately at grance.py:491 and schema builds only query and mutation roots. I wrapped Grance.__init__ in memory to delete the attribute after initialization. All 55 tests still passed, including tests/test_grance.py:132. Only the allocation qualifies for removal. Keep the method, exception and message.


### F4 (survived) The dice test accepts a dropped argument

`tests/graphqljs/test_04_passing_arguments.py:17`

I removed num_sides from the resolver kwargs in memory. The original test still passed with three randint(1, 6) calls. With numSides set to 9, the intact resolver made three (1, 9) calls and the altered resolver made three (1, 6) calls. Both returned [2, 2, 2] under the constant mock. The basic types example supplies no side count.

Keep the result assertion and compare the full mock call list against three calls with the non-default bound. This is a reproducible test defect. No runtime dice bug or speedup is claimed.

## Separate performance proposals

### 10wh (vetoed) Reusing the public schema breaks callers

I reran the 10wh.md prototype on 2,000 fields with 12 paired batches of 20 checked queries. The geometric speedup was 8.402x and the lower 95% interval endpoint was 7.379x. The fixed-schema benchmark clears 1.5x.

Reading schema before registering a mutation works in Grance, as required by tests/test_grance.py:146. Reuse instead reported that mutation was unconfigured. Removing x from a returned query root field map also broke the next {x} only under Reuse. Registration invalidation alone would leave this second failure. Both execute and ASGI (asgi.py:138) consume the public property. Reject this prototype.


### ci-wins (disproved) Net CI savings are unverified

ci.yml:23-29 selects Python 3.14 before installing Poetry. The 4.453 s estimate compares a cold local install with repeat installs on Python 3.12 in an existing environment. It excludes cache lookup, transfer and save costs. No hosted comparison establishes at least one second saved. Keep the workflow and actions.lock unchanged.
