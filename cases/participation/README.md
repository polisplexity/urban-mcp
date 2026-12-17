# What share of consultation responses came through the web?

Madrid published **50,649 survey responses in 19 consultations** between 2004 and 2013. Fourteen consultations report both online and in-person counts. Those cover 44,614 responses, of which 6,555 came through the web and 38,059 were in person.

The result of **14.693% online** describes responses in those fourteen consultations. It cannot establish turnout, channel preference or how well the sample reflects Madrid residents. The source has no count of unique people eligible to participate.

## Choose the denominator

| Question | Calculation | Full archive |
| --- | --- | ---: |
| How many recorded responses are in consultations with both counts? | 44,614 / 50,649 | 88.085% |
| What share of those responses were online? | 6,555 / 44,614 | 14.693% |
| What is the average if each comparable consultation gets equal weight? | Mean of the 14 unrounded online shares | 13.841% |

The first measure is reporting coverage within the file. The second gives larger consultations more weight. The third gives each consultation one vote in the average. None corrects for recruitment, unequal access or self-selection.

- The [municipal catalog and workbook](ATTRIBUTION.md) identify 882 Centro responses as mobile despite their position under the online heading. These stay visible in a separate field.
- Chamberí, Salamanca I, Salamanca II and Retiro have no online count recorded. Even when a reported count equals the total, we do not convert a blank into an observed zero. The five excluded consultations account for 6,035 responses.
- No 2012 record appears in this extract. A filter for that year returns no rows and undefined coverage. In 2004 there are rows and coverage is zero. Neither result means nobody participated.
- The two 2013 consultations differ by +1.045 percentage points, comparing Hortaleza in October against Fuencarral-El Pardo in September. They cover different places and months. That difference cannot identify an effect of changing channels.

## Run the case

From this directory, build the isolated image once. The three commands after the build print the native result, check the protocol and start a read-only stdio server, respectively.

```sh
docker compose build surveys
docker compose run --rm --no-deps -T surveys native
docker compose run --rm --no-deps -T surveys test
docker compose run --rm --no-deps -T surveys serve
```

A local client can insert `-f` and the absolute [compose.yaml](compose.yaml) path after `docker compose`. Runtime networking is disabled.

| Tool | Arguments | Result |
| --- | --- | --- |
| `consultation_channels` | `{"first_year":2004,"last_year":2013}` | Inclusive filter, all matching rows, both averages, coverage, exclusions and years without rows |
| `compare_consultations` | `{"left":"2013-09","right":"2013-10"}` | Right minus left in percentage points, null if either channel breakdown is incomplete |
| `audit_consultation` | `{"responses":200,"online":70,"in_person":90,"other":20}` | Missing channel count, coverage and bounds on the online share for supplied totals |

The last example is synthetic. Of 200 responses, 180 have a classified channel. If none of the remaining 20 are online, the share is 35%. If all are online, it is 45%. These are bounds on missing classifications, not a confidence interval. A single share is reported only when all responses are classified. With no responses the share is undefined.

For a closed invitation group only, the caller may also pass `"invited":500` and `"unique_respondents":175` in the same request. The resulting invitation response rate is 35% even if those people filed 200 responses. The caller must verify membership and deduplicate people before aggregation. Omit both fields for an open consultation or an uncertain invitation list. Never substitute the number of surveys for unique respondents.

## Applying this to a new consultation

Use approved aggregate counts from one process, stage and period. Establish mutually exclusive definitions of online, in-person and other known modes. Each response belongs to one mode or remains unclassified. A blank channel field does not establish zero responses. If the known tallies cannot be separated, resolve the overlap before using the calculator. Counts must be integers from zero through one billion.

Confirm the collection purpose, notice and applicable consent or other authorization with the responsible team before reusing data. Check disclosure rules for small counts. Use only aggregates cleared for this purpose and client. The tools cannot verify permissions, infer consent or protect a sensitive group from identification through totals. Do not send names, individual answers, free text, contact details or participant identifiers. No tool submits, publishes or modifies a contribution.

## Existing interfaces and limits

| Interface | What it provides | Fit for this operation |
| --- | --- | --- |
| Madrid CKAN and [CKAN MCP](https://github.com/ondata/ckan-mcp-server) | Catalog search, resource metadata and queries on active DataStore tables | The native catalog reported this CSV inactive in DataStore. Its row query returned HTTP 404. Direct CSV and XLS downloads succeeded. A generic query cannot resolve the mobile exception without the publisher note. |
| [Decidim surveys](https://docs.decidim.org/es/develop/admin/components/surveys.html) and [public GraphQL](https://omastadi.hel.fi/api/docs) | Survey exports for administrators and instance-dependent public data | An authorized operator would need to establish channel provenance, deduplication and an invitation frame. Public project counts alone cannot provide them. |
| [CONSUL Democracy voting](https://docs.consuldemocracy.org/docs_general/participation-processes/voting) | Voting questions, booths, counts and results | Polls require distinct rules for eligible voters, ballots and channels. A ballot total cannot stand in for survey responses. |

The [Decidim](https://github.com/decidim/decidim/blob/develop/publiccode.yml) and [CONSUL](https://github.com/consuldemocracy/consuldemocracy/blob/master/publiccode.yml) repositories declare AGPL-3.0-or-later. No platform code, user record or voting data are bundled. The historical file does not identify an installation version. The [local tools](../../urban_mcp_participation/server.py) wrap only [aggregate arithmetic](../../urban_mcp_participation/channels.py). No external MCP server or administrative export was run.

## Reproduction

See the [source receipt](ATTRIBUTION.md) for exact assets, license, transformations and hashes. From the repository root, `python -m urban_mcp_participation.prepare ORIGINAL.csv NEW.csv` checks the original bytes and rebuilds the extract. Routine checks use the committed table. The [regressions](../../tests/test_participation.py) cover the two denominators, the mobile exception, missing values, empty periods, bounds and invitation consistency.

The [stdio receipt](evidence/stdio.json) covers all 55 year ranges, 342 ordered pairs of distinct months, four supplied examples, ten expected errors and recovery. A separate local client used xlrd 2.0.2 to read the publisher workbook, convert Excel dates and compare columns A, B, D, E and F in rows 5–23 against the API outputs after the mobile correction. The two formats come from the same publisher. This is computational reproduction. No host-agent trial, independent review or representative population estimate is claimed.
