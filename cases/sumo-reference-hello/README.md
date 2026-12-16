# Hello SUMO input review

**Six files verified for local synthetic tests on 16 December 2026.** The [review receipt](evidence/asset-review.json) covers the prebuilt network and its inputs. The example has one vehicle and no municipal observations. The runtime, MCP comparison and agent workflow remain pending for this example.

Use the [read-only MCP inspector](binding.md) to examine the route and the planned native and upstream calls. It runs without starting a simulation.

## Reproduce the check

Use Python 3.12 from the repository root. The first command shows the plan. The second downloads only missing files over HTTPS from the pinned Eclipse SUMO revision. It needs no account. The last command checks the same files offline without writing a receipt.

```sh
python tools/reference_case.py
python tools/reference_case.py --fetch-for-review
python tools/reference_case.py --check-local
```

Keep all six original filenames together in `.urban-mcp/cases/sumo-reference-hello/inputs/`. The [checker](../../tools/reference_case.py) compares the [manifest](case.json) with the reviewed file identities, then checks byte lengths, SHA-256 digests and Git blob IDs. It parses the verified bytes without expanding paths or downloading XML schemas. After a successful fetch, compare `.urban-mcp/cases/sumo-reference-hello/data-review-receipt.json` with the [review receipt](evidence/asset-review.json). A successful check reports `reference_assets_verified`, `execution_ready: false` and `engine_executed: false`.

If an input fails its digest check, preserve the failed copy outside the input directory for inspection. Restore the exact upstream bytes before retrying. Changing line endings can invalidate the file. The default Docker `preflight` command checks registry metadata. To check the cached files separately after building the profile, run the following command.

```sh
docker compose --profile preflight run --rm --build preflight tools/reference_case.py --check-local
```

## Which files belong together?

The [upstream directory](https://github.com/eclipse-sumo/sumo/tree/9a562c33fc452272ccd1fe5790632ae4e5ba7dc3/tests/complex/tutorial/hello/data) also contains a seventh file, `hello.netccfg`. The [upstream test runner](https://github.com/eclipse-sumo/sumo/blob/9a562c33fc452272ccd1fe5790632ae4e5ba7dc3/tests/complex/tutorial/hello/runner.py) uses it to rebuild the network with netconvert before simulation. That step would overwrite the pinned network. This review uses the original prebuilt network unchanged. A rebuild would require a separate directory, converter version, configuration and output hash.

| File | Role in the six-file set |
| --- | --- |
| `hello.sumocfg` | Native entry point with a time window from 0 to 10,000 seconds. It references the network, demand and GUI settings by basename. It specifies no seed or step length. |
| `hello.net.xml` | Network format 0.13. Two external edges, `1to2` and `out`, connect through junction 2. Lane lengths are 500 m and 1 m. The internal connector is separate. |
| `hello.rou.xml` | Vehicle `veh0`, type `Car`, is scheduled at second 1 on `route0` through both external edges in order. Arrival remains unmeasured. |
| `hello.settings.xml` | Viewport and playback delay for the graphical interface. The delay does not specify the simulation time step. |
| `hello.nod.xml` | Three construction nodes in local coordinates. Check their IDs against the network junctions. |
| `hello.edg.xml` | Construction edges. Verify their endpoints against the original nodes and the compiled external edges. |

The [tutorial](https://sumo.dlr.de/docs/Tutorials/Hello_SUMO.html) uses metres. The [network location fields](https://sumo.dlr.de/docs/Networks/SUMO_Road_Networks.html) specify an x offset of 250 m and `projParameter="!"`. The original x range is −250 to 251 m. The converted range is 0 to 501 m. Keep this coordinate system local. File generation dates and format numbers cannot identify a city, an observation year or the simulator used in a later run.

## Rights and attribution

Credit **Eclipse SUMO project, Hello SUMO tutorial test inputs**. Copyright remains with the respective authors or their employers, as described in the [project notice](https://github.com/eclipse-sumo/sumo/blob/9a562c33fc452272ccd1fe5790632ae4e5ba7dc3/NOTICE.md).

The [test suite instructions](https://github.com/eclipse-sumo/sumo/blob/9a562c33fc452272ccd1fe5790632ae4e5ba7dc3/tests/README_Tests.md) extend [EPL-2.0](https://github.com/eclipse-sumo/sumo/blob/9a562c33fc452272ccd1fe5790632ae4e5ba7dc3/LICENSE) to test inputs in subdirectories, including files without individual notices. The network also carries its own EPL-2.0 header. This review covers unchanged local downloads and synthetic tests. Preserve all headers. Urban MCP publishes the file identities and check results only. Upstream treats modified test inputs as derivative works. Review the source, licence and notice requirements before distributing any files or derivatives.

## What remains open?

The [negative tests](../../tests/test_hello_assets.py) exercise missing, swapped and unsafe references, mismatched nodes, disconnected routes and invalid vehicle references. Input checks alone cannot establish travel times or compatibility with a particular server.

1. [#4](https://github.com/polisplexity/urban-mcp/issues/4) has a [verified input mapping](evidence/binding-20261216.json) and a [separate inspection tool](binding.py). Running the proposed control sequence remains pending.
2. [#5](https://github.com/polisplexity/urban-mcp/issues/5) runs and repeats a native baseline with resource and lifecycle checks.
3. [#6](https://github.com/polisplexity/urban-mcp/issues/6) compares MCP results, errors and shutdown against that baseline.
4. [#7](https://github.com/polisplexity/urban-mcp/issues/7) checks a separate agent's use of the operation and its handling of incomplete inputs.

The [historical Bologna and Ingolstadt experiments](../two-city-sumo/README.md) have separate data, runtime and evidence. The [independent third-city requirement](../../docs/product-qualification.md) remains open.
