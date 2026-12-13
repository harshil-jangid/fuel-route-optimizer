# 01 · Requirements and assumptions

What Spotter asked for, what the brief leaves open, and the assumptions this project makes to close each gap. Every assumption here is repeated in the README so a reviewer sees it without opening this folder.

## What the brief asks for

| # | Requirement | Brief wording |
| --- | --- | --- |
| R1 | An API that takes a start and a finish location, both in the USA | "takes inputs of start and finish location both within the USA" |
| R2 | Return a map of the route | "Return a map of the route" |
| R3 | Return the optimal places to fuel along the route | "optimal mostly means cost effective based on fuel prices" |
| R4 | The vehicle has a 500-mile maximum range, so a trip may need several stops | "maximum range of 500 miles" |
| R5 | Return the total money spent on fuel at 10 miles per gallon | "total money spent on fuel" |
| R6 | Use the supplied fuel price file | the attached CSV |
| R7 | Find a free map and routing API | "Find a free API yourself" |
| R8 | Build in the latest stable Django (6.1.4 at the time of writing) | Requirements |
| R9 | Submit within 3 days of receiving the exercise; cutoff about 2:25 AM IST, Tuesday, Dec 15, 2026 | Requirements |
| R10 | Return results quickly, the quicker the better | Requirements |
| R11 | Call the routing API as little as possible: one call is ideal, two or three acceptable | Requirements |
| R12 | A Loom of 5 minutes or less: the API working in Postman or similar, plus a quick code overview | Requirements |
| R13 | Share the code on GitHub | Requirements |

Implied: about 4% of candidates advance, so code quality, commit history, tests and README are judged alongside the result.

## What the brief leaves open

| Gap | Why it matters |
| --- | --- |
| Input format: place name, street address or coordinates | Turning text into coordinates can cost extra API calls (R11) |
| Fuel in the tank at the start | Moves the total cost more than any other choice |
| Fuel left on arrival | Changes how much is bought |
| What "a map" is: an image, GeoJSON, an HTML page or a link | Shapes the response |
| Where each station is: the file has no coordinates | The hardest technical problem; see [02-data.md](02-data.md) |
| How far off the route a station may be, and whether the detour counts | Decides which stations are candidates |
| Stations listed several times with different prices (487 of them) | Which price to use |
| Canadian rows in the file (620) | The brief is USA only |
| Whether geocoding the inputs counts toward the call limit | Decides whether inputs are resolved locally |
| Fuel type and vehicle type | The file lists truck stops; affects the routing profile |
| Tank size | Follows from 500 miles at 10 mpg: 50 gallons |
| Whether "optimal" weighs time or detours ("mostly" cost) | What the optimizer minimizes |
| Endpoint shape, authentication, error format, tests, deployment, documentation | Left to the candidate |
| Alaska and Hawaii | Not reachable by road from the lower 48 |

## Assumptions

| # | Assumption | Reason |
| --- | --- | --- |
| A1 | `start` and `finish` accept "City, ST", "lat,lng" or a US street address. City names and coordinates resolve locally at no API cost; only a street address falls back to the provider's geocoder | Keeps most requests at one routing call (R11) |
| A2 | Contiguous US only. Canadian rows are dropped at import; Alaska, Hawaii and non-US inputs get a 422 | R1 |
| A3 | The truck starts empty and buys its first fuel at the cheapest corridor station within 50 miles of the start. `start_fuel_gallons` overrides this, and 50 gives the full-tank reading | Every gallon the trip burns is paid for, so short trips never show $0 |
| A4 | The truck arrives near empty: it never buys fuel it will not burn before the destination | Fuel left at the end is money spent on nothing for this trip; edge cases in [06-algorithms.md](06-algorithms.md) |
| A5 | The tank holds 50 gallons, and any amount up to the free space can be bought | 500 miles at 10 mpg |
| A6 | A station sits at its city's Census point; a station whose city point is within 5 miles of the route counts as on it. Both are checked against real data in Phase 2 | The file has no coordinates |
| A7 | Detour miles to reach a station are not added to fuel used or to range; each stop reports `off_route_miles` | Most stations sit on the highway at an exit, so the real detour is near zero |
| A8 | A station listed several times takes the average of its prices | The file is one undated snapshot; nothing says which listing is current |
| A9 | Prices are USD per gallon, retail, constant for the trip | One snapshot |
| A10 | The default strategy minimizes total fuel cost; ties go to the farther station. Other strategies are selectable per request | "mostly cost effective"; see A16 |
| A11 | Routing uses OpenRouteService with the truck profile, one call per uncached request. Geocoding counts toward the limit, which is why inputs resolve locally | R7, R11 |
| A12 | The map is GeoJSON in the response plus a `map_url` to an HTML page. The page's base map tiles load in the browser and never call the routing API | R2, R11 |
| A13 | Identical requests are cached for 24 hours, costing zero routing calls | R10, R11 |
| A14 | The total is the sum of each stop's cost rounded to cents, so the lines add up | R5 |
| A15 | No authentication; anonymous requests are throttled at 60 a minute | Protects the free routing quota |
| A16 | Fuel stop strategy (`strategy`) and route preference (`route`) are separate, swappable choices made per request | Future goals such as fewest stops or shortest route need no change to the service; see [05-lld.md](05-lld.md) |
