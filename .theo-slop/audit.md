# Stage 1 audit

Reviewed src/grance and all seven test modules at ddf50b7c4367d0918abcca8a6cf821cc73f80b8e. Seven fresh pytest processes each passed 55 tests. Median wall time was 0.635163523 s. No flakes observed.

## F1 Model defaults disappear from schema introspection

`src/grance/grance.py:453`

Define Item(BaseModel) with n: int and register get(item: Item = Item(n=4)) -> int returning item.n. Execute {get}, print the schema and inspect Query.fields.args.defaultValue via __type.

Execution returns 4. SDL says get(item: ItemInput!): Int! and introspection reports null for defaultValue. Clients infer a required argument even though omission works.

Verify a round trip through introspection preserves the default {n: 4} and still passes an Item to the resolver.

## F2 Converted operation names silently replace earlier resolvers

`src/grance/grance.py:476`

Register two zero-argument queries named foo_bar and fooBar returning the strings first and second with the default converter. Execute {fooBar}.

Only second is reachable. Both map to the same dictionary key and registration raises no conflict. Mutation registration shares this code.

Check intended override behavior before rejecting collisions within each operation kind. Query and mutation namespaces are separate.

## F3 Unused subscription dictionary

`src/grance/grance.py:356`

Run git grep -n _subscription -- src and inspect subscription() at line 491.

The initializer is the only occurrence. Registration raises NotImplementedError and schema construction never reads the dictionary.

Remove only the unused private allocation after confirming the public exception test still passes.

## F4 The dice test cannot detect a dropped numSides value

`tests/graphqljs/test_04_passing_arguments.py:17`

Wrap app._query['rollThreeDice'].resolve in memory to pop num_sides from kwargs before calling the original resolver. Run test_main with the same constant randint mock.

The test still passes. Six equals the default and the mock ignores its upper bound. The list length still checks numDice.

Keep the test. Supply a non-default side count and check all three randint calls use that bound.

## Test retention

No whole test merits deletion. The two hello examples exercise direct execution and FastAPI transport separately. The only sleep (tests/test_asgi.py line 22) yields control with asyncio.sleep(0) in an async resolver. No timed delay or victim sleep was flagged.

The public identity helper has no in-tree callers but is reachable through grance.util.subr. Preserve it pending compatibility review. All findings await independent verification.
