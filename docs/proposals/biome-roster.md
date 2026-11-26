# Proposal: places and creatures drawn from US biomes

Status: **adopted into the config on 2026-11-26** (sections 6, 7 and 8:
species, the four new moves, the six locations and the starters), untuned.
The per-species body plans (section 8.3) followed the same day, in
`skin/bodies.json` and `skin/bodies.py`. The landscape backgrounds of 8.3
and the open questions in sections 9 and 10 are not done yet. See `docs/tuning-log.md` for what was written and
how the learnsets were filled in.

Data tables cited here:

- [`data/bailey-provinces.csv`](data/bailey-provinces.csv): USDA Forest
  Service province areas, copied from the source, with each province's
  division.
- [`data/biome-roster.csv`](data/biome-roster.csv): the full draft roster
  (stats, moves, body plan and visual hook for every species).
- [`data/name-clearance.csv`](data/name-clearance.csv): the web search result
  for every name (section 6.1).

## Summary

- Rank US land by a published ecoregion table (USDA Forest Service, Bailey
  ecoregions), group it into six game biomes that each cover 12–21% of US
  land, and make each biome one location.
- Give each location a **home type**, so one of the six types (and its skin
  colour) dominates it. The six homes line up with the skin's existing type
  hues: green forest, gold plains, blue swamp, violet mountains, red desert
  and pale teal arctic.
- Draft 37 species, one per real animal, 6 or 7 per location, each with a
  fixed `(animal, type, signature move theme)` triple, a role, a rarity and
  base stats in the current 20–90 range.
- Everything fits the current rules: 6 types, 4 stats, stun and bleed, 5
  rarity tiers, per-location values. No 7th type and no new mechanic is
  needed. Four optional new moves use existing move kinds.
- The biggest visual gain isn't in the config at all. Today the skin picks
  a creature's silhouette from its **type**, so an otter, an alligator and a
  spoonbill would all be drawn as the same finned blob. A per-species
  **body plan** (skin data, outside the ruleset) fixes that.

---

## 1. What's wrong today

- Three locations (Hollow Cave, Cinder Rift, Tidal Deep) differ only in
  numbers and in which of the same 14 species they hold. Location 0 holds all
  14.
- `skin/make_assets.py` draws each sprite from type, rarity and stats. The
  shape is chosen by type alone (Brine is always "a single rounded blob with
  fins, no feet"), so two species of one type look like siblings.
- Names like Cinderpup or Pebblepaw describe a type, not an animal, so they
  don't help a player tell creatures apart.

A real animal gives each species a silhouette, a palette and a behaviour
that suggests its role (a chipmunk stuffing its cheeks is a catcher; a
bighorn ram head-butting is a stunner).

---

## 2. US biomes ranked by land area

**Source.** USDA Forest Service, *Ecological Subregions of the United
States*, Appendix 3: "Approximate area and proportionate extent of
ecoregions at the province level in the United States" (Bailey's ecoregion
system). The total is 3,592,800 sq mi, covering all 50 states plus Puerto
Rico. Areas are given to the nearest 100 sq mi. Each province belongs to a
**division**, which is a climate-and-vegetation zone (Bailey's divisions
follow Köppen climate types). The province table is copied into
[`data/bailey-provinces.csv`](data/bailey-provinces.csv), and the sums below
come from it.

**Why this source.** The EPA Level I ecoregions (CEC 1997, Omernik and
Griffith 2014) are the other standard framework, and their names are used
below as a cross-check. However, no published table of Level I areas for the
US turned up. Computing one means downloading the EPA shapefile, which is
offered as a follow-up. Bailey's table is published, official and complete.

### 2.1 By Bailey division

| Rank | Division (Bailey) | Area (sq mi) | Area (km²) | % of US | of which mountain provinces |
| --- | --- | ---: | ---: | ---: | ---: |
| 1 | Temperate Steppe (northern Great Plains, Rockies) | 650,600 | 1,685,000 | 18.1 | 225,900 |
| 2 | Hot Continental (eastern broadleaf forest) | 449,000 | 1,163,000 | 12.5 | 74,500 |
| 3 | Subtropical (southeastern mixed forest, coastal plain) | 419,900 | 1,088,000 | 11.7 | 8,800 |
| 4 | Temperate Desert (Great Basin) | 309,800 | 802,000 | 8.6 | 43,600 |
| 5 | Tropical/Subtropical Steppe (southwest plateau, plains) | 304,000 | 787,000 | 8.5 | 50,200 |
| 6 | Prairie (tallgrass parkland) | 298,300 | 773,000 | 8.3 | 0 |
| 7 | Subarctic (Alaska taiga) | 269,200 | 697,000 | 7.5 | 184,400 |
| 8 | Tundra (Alaska) | 250,700 | 649,000 | 7.0 | 161,100 |
| 9 | Warm Continental (Great Lakes, New England mixed forest) | 190,900 | 494,000 | 5.3 | 43,600 |
| 10 | Tropical/Subtropical Desert (Mojave, Sonoran, Chihuahuan) | 172,900 | 448,000 | 4.8 | 0 |
| 11 | Marine (Pacific Northwest, coastal Alaska) | 132,200 | 342,000 | 3.7 | 117,300 |
| 12 | Mediterranean (California) | 127,300 | 330,000 | 3.5 | 93,200 |
| 13 | Savanna (Everglades, Puerto Rico) | 11,500 | 30,000 | 0.3 | 3,700 |
| 14 | Rainforest (Hawaii) | 6,500 | 17,000 | 0.2 | 6,500 |

Bailey files mountain ranges under the division of the lowland around them,
so the Rockies sit mostly inside Temperate Steppe and Temperate Desert.
For a game, the mountains are their own place, so section 2.2 pulls them
out.

### 2.2 Grouped into game biomes

| Rank | Game biome | Bailey provinces (codes) | Area (sq mi) | % of US | EPA Level I equivalent |
| --- | --- | --- | ---: | ---: | --- |
| 1 | Great Plains (grassland) | 251, 255, 311, 331, 332 | 740,600 | 20.6 | Great Plains |
| 2 | Desert and semidesert Southwest | 313, 315, 321, 322, 341, 342 | 675,300 | 18.8 | North American Deserts, Southern Semiarid Highlands |
| 3 | Eastern hardwood forest | 212, M212, 221, 222, M221, M222 | 639,900 | 17.8 | Eastern Temperate Forests (north and centre), Northern Forests |
| 4 | Alaska tundra and taiga | all of divisions 120 and 130 | 519,900 | 14.5 | Tundra, Taiga |
| 5 | Western mountains | M242, M261, M262, M313, M331, M332, M333, M334, M341 | 466,300 | 13.0 | Northwestern Forested Mountains, Temperate Sierras |
| 6 | Southeastern coastal plain and wetlands | 231, 232, 234, M231, 411 | 427,700 | 11.9 | Eastern Temperate Forests (south), Tropical Wet Forests |
| – | Everything else | 242, M244, M245, 261–263, M411, M423 | 123,100 | 3.4 | Marine West Coast Forest, Mediterranean California, Hawaii |

The six biomes cover 96.6% of US land. Grouping is a judgement call, and
these are the main choices:

- **Plains** includes Bailey's tallgrass Prairie division and the lowland
  provinces of Temperate Steppe. The Palouse (part of 331) is folded in.
- **Desert** includes the dry steppe and semidesert of the Southwest
  (310 lowland provinces), not only true desert.
- **Mountains** counts the Cascades (M242) and Sierra Nevada (M261) along
  with the Rockies.
- **Southeast** counts the southern pine and mixed forest of the coastal
  plain together with the Everglades, because the wetlands are what make it
  look different from the eastern forest.

**Population.** Neither source tabulates population by ecoregion. The CEC
puts about 160 million people, over 40% of North America's population, in
the Eastern Temperate Forests Level I region (which covers the eastern
forest and southeastern biomes above). That makes the eastern forest the
best-known landscape, and a natural starting location. An exact US split
would need a GIS overlay of census data on the EPA layer; see
[Open questions](#10-open-questions).

---

## 3. Recommended shortlist: six locations

Six locations and six types make it possible to give each location its own
home type, and so its own colour, matching the hue the skin already draws
for that type (`TYPE_HUE` in `skin/make_assets.py`).

| Location | Game biome | Home type (skin hue) | Why it works as a location | What "depth" can show (skin only) |
| --- | --- | --- | --- | --- |
| 0 Eastern Hardwood Forest | Eastern hardwood forest (17.8%) | Moss (green) | The most familiar US landscape and home to most people, so a gentle start. Green canopy, leaf litter and fireflies make it instantly readable. | Deeper into the hollow, under a thicker canopy |
| 1 Great Plains | Great Plains (20.6%, the largest) | Spark (gold) | Open gold grass under big skies. The plains are known for thunderstorms, which justifies Spark as its home. Herds and burrowing colonies give strong silhouettes. | Farther from the road while a storm builds |
| 2 Southern Swamp | Southeastern coastal plain and wetlands (11.9%) | Brine (blue) | Dark water, cypress and sawgrass are the clearest "water" landscape in the lower 48, and the wading birds are vivid. | Deeper water |
| 3 High Rockies | Western mountains (13.0%) | Quartz (violet) | Rock, scree and snowfields. Horned and armoured animals fit Quartz, and a violet dusk on granite reads well. | Higher altitude (the skin can draw depth as climbing) |
| 4 Desert Southwest | Desert and semidesert (18.8%) | Ember (red-orange) | Red rock and heat. Its reptiles have the strongest colours in the roster (the Gila monster's beadwork). | Deeper into the canyon, later into the night |
| 5 Arctic Tundra | Alaska tundra and taiga (14.5%) | Gale (pale teal) | White and open, wind-scoured, with the strongest contrast of any location. A large share of US land even though few people live there. | Farther north |

Two strong candidates that are left out:

- **Pacific Northwest rainforest** (Marine division, 3.7%): very distinctive
  (moss, banana slugs, salmon, Roosevelt elk), but small, and its look
  overlaps the eastern forest (Moss) and the swamp (Brine). It's the best
  seventh location if one is wanted. Animals: Roosevelt elk, banana slug,
  Pacific salmon, Olympic marmot, sea otter, northern spotted owl (NPS
  Olympic).
- **California chaparral** (Mediterranean, 3.5%): small, and mostly
  mountains in Bailey's table.

---

## 4. Characteristic animals by biome

Each list is of animals that an official National Park Service or US Fish
and Wildlife Service page features for a park in that biome. **Bold**
animals are used in the roster. The rest are alternates.

| Biome | Reference park(s) | Characteristic animals | Source |
| --- | --- | --- | --- |
| Eastern hardwood forest | Great Smoky Mountains NP; Shenandoah NP | **black bear** (densest population in North America), **white-tailed deer**, elk, **squirrels**, **chipmunks**, Carolina northern flying squirrel, **synchronous fireflies**, salamanders ("Salamander Capital of the World"), brook trout, wild turkey, northern river otter, peregrine falcon, bobcat, **eastern box turtle**, **timber rattlesnake** | [GRSM animals][grsm], [GRSM fireflies][grsm-ff], [SHEN animals][shen] |
| Great Plains | Wind Cave NP; Badlands NP; Tallgrass Prairie NPres | **American bison**, **pronghorn**, **prairie dog** (keystone species), **black-footed ferret**, elk, bighorn sheep, golden eagle, prairie rattlesnake, American badger, coyote, **black-tailed jackrabbit**, thirteen-lined ground squirrel, **monarch butterfly** | [WICA animals][wica], [BADL wildlife][badl], [TAPR mammals][tapr-m], [TAPR nature][tapr] |
| Southern swamp | Everglades NP; Big Cypress NPres | **American alligator** (Florida's largest reptile), American crocodile, **Florida panther**, **river otter**, bobcat, black bear, anhinga, egrets and herons, **roseate spoonbill**, **green treefrog**, **Florida gar**, eastern lubber grasshopper | [EVER wildlife][ever], [EVER reptiles][ever-r], [EVER birds][ever-b], [BICY animals][bicy] |
| High Rockies | Rocky Mountain NP; Glacier NP | **elk**, **bighorn sheep**, **American pika** (stores haystacks for winter), **yellow-bellied marmot**, **grizzly bear**, mountain goat, **wolverine** (largest of the weasel family, very nomadic), moose, mule deer, white-tailed ptarmigan, golden eagle, boreal toad | [ROMO wildlife][romo], [ROMO mammals][romo-m], [GLAC animals][glac], [GLAC mammals][glac-m] |
| Desert Southwest | Saguaro NP; Joshua Tree NP; Big Bend NP | **roadrunner**, horned lizard, **Gila monster**, **kangaroo rat**, **collared peccary** (javelina), coati, jackrabbit, **desert tortoise** (federally threatened), Gambel's quail, kit fox, ringtail, diamondback rattlesnake, tarantula, **scorpion**, desert bighorn | [SAGU animals][sagu], [JOTR animals][jotr], [BIBE animals][bibe] |
| Arctic tundra and taiga | Denali NP; Gates of the Arctic NP | **caribou**, grizzly bear, Dall sheep, moose, snowshoe hare, **Canada lynx**, **muskox**, **ptarmigan**, **lemmings**, arctic ground squirrel, **arctic tern** (longest migration of any bird), common loon, wood frog, arctic grayling, polar bear (Arctic NWR coast) | [DENA wildlife][dena], [GAAR wildlife][gaar], [Arctic NWR][anwr] |

Facts in the visual hooks below (for example, that scorpions glow under
ultraviolet light, or that ptarmigan turn white in winter) are common
natural history, not quoted from these pages.

---

## 5. How a real animal maps to the current rules

### 5.1 The characteristic triple

Every species gets a fixed triple **(animal, type, signature move theme)**:

- **animal**: presentation only. It lives in `labels/` (name) and in skin
  data (body plan, palette), never in `config/`, since the engine knows
  only ids and numbers.
- **type**: one of the six existing types, `species.type`.
- **signature move theme**: the type of the move the species is known for,
  plus its effect if it has one (stun, bleed or heal). It's often off-type,
  which is how the current rules already give a species a second element:
  Cinderpup (Ember) learns Spark Snap today. No dual typing is needed.

The owner's example `(squirrel, grass, gale)` becomes
`(eastern gray squirrel, Moss, Gale)`: Moss is the type called "grass" in
that example, and the gale theme is its leaping Gale Cut.

### 5.2 What each type means for a real animal

The six types form a ring (`type_chart_ppm`): each type deals 2× to the next
two and ½× to the one opposite.

| Type | Beats (2×) | Resisted by (½×) | Animals that fit |
| --- | --- | --- | --- |
| Ember (T0) | Moss, Gale | Brine | heat-adapted, venomous or fierce; red, orange or tawny |
| Moss (T1) | Gale, Brine | Quartz | forest dwellers, grazers and browsers; green and brown camouflage |
| Gale (T2) | Brine, Quartz | Spark | fliers, gliders, migrants, open-sky and wind-swept animals |
| Brine (T3) | Quartz, Spark | Ember | aquatic and semi-aquatic animals; wading birds |
| Quartz (T4) | Spark, Ember | Moss | shells, horns, armour, rock and burrow dwellers |
| Spark (T5) | Ember, Moss | Gale | twitchy speed, glow, eyeshine, storm country |

### 5.3 Roles, stats, statuses and rarity

- **Four stats.** Each role has a stat shape, kept within the spec's base
  range of about 20 to 90. Totals by rarity follow the current config:
  commons about 185–230, uncommons 190–230, rares 235–250, epics 275–280,
  legendaries 320–330 (The Old Flame is 340).

  | Role | Shape (HP / ATK / DEF / SPD) |
  | --- | --- |
  | tank | high HP and DEF, low SPD |
  | damage | high ATK |
  | fast | high SPD, low DEF |
  | healer | modest stats, bigger charge pool (34–36), learns Mend (and sometimes Rally) |
  | catcher | low total (~185–195), `catcher: true` |
  | stunner | learns a stun move: Daze, Static Jolt or a new stun move |
  | bleeder | learns a bleed move: Rend, Shard Gash or a new bleed move |

- **Two statuses.** Stun stands for knock-backs, alarm calls, flashes and
  charges. Bleed stands for claws, quills, tusks and fangs. **Venom is shown
  as bleed** (ongoing damage), and its name lives in the move label. That
  keeps the decided "exactly two statuses" rule.
- **Rarity.** A simple rule players can feel: common = seen on any walk;
  uncommon = needs some luck; rare = a specialist or a sharp eye; epic =
  elusive or dangerous; legendary = the biome's emblem or apex animal.
  Several legendaries are also genuinely rare in life (Florida panther,
  black-footed ferret, wolverine).
- **Catchers.** Each location has exactly one catcher, always common, and
  each is an animal that gathers or hoards: chipmunk cheek pouches, the
  pika's haystacks, a prairie dog colony, kangaroo rat seed caches.

---

## 6. Draft roster

37 species: 7 in the starter location, 6 in each other location. Type
counts: Moss 7, Quartz 7, Ember 6, Gale 6, Spark 6, Brine 5. Every name is
new. Full stats, pools, moves and body plans are in
[`data/biome-roster.csv`](data/biome-roster.csv).

"Body plan" is for the skin (section 8.3). Move numbers are current config
move ids. "new" marks one of the optional moves in section 7.

| id | Name | Animal | Type | Theme | Rarity | Role | HP/ATK/DEF/SPD | Signature moves | Body plan | Visual hook |
| ---: | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Leafdart | eastern gray squirrel | Moss | Gale | common | fast (starter) | 55/50/45/75 | 5 Gale Cut | small quadruped | grey, huge question-mark tail |
| 2 | Pouchling | eastern chipmunk | Moss | Quartz | common | catcher | 50/40/40/55 | 9 Quartz Chip | small quadruped | dark back stripes, puffed cheeks |
| 3 | Loamback | eastern box turtle | Moss | Quartz | common | tank | 80/35/70/25 | 9, 4 Moss Crush | shelled | high dome, orange-yellow blotches |
| 4 | Fernhart | white-tailed deer | Moss | Brine heal | uncommon | healer | 60/35/45/60 | 15 Mend | hoofed | white tail flag raised, antler crown |
| 5 | Glimmerwick | synchronous firefly | Spark | Spark stun | rare | stunner | 50/50/45/90 | 13 Daze, 17 Static Jolt | winged insect | yellow-green lantern that flashes in bursts |
| 6 | Ashrattle | timber rattlesnake | Ember | Ember bleed | epic | bleeder | 70/80/60/70 | new Fang, 14 Rend | serpent | dark chevrons, black tail, raised rattle |
| 7 | Hollowmaw | American black bear | Moss | Quartz bleed | legendary | damage | 90/90/80/70 | 18 Shard Gash, 4 | large quadruped | big black mass, tan muzzle |
| 8 | Yipmound | black-tailed prairie dog | Spark | Quartz | common | catcher | 50/40/40/60 | 9 | small quadruped | upright sentinel pose, black tail tip |
| 9 | Crackleear | black-tailed jackrabbit | Spark | Gale | common | fast (starter) | 52/55/38/85 | 11 Spark Snap, 5 | small quadruped | enormous black-tipped ears |
| 10 | Regalwing | monarch butterfly | Gale | Moss heal | uncommon | healer | 50/30/40/75 | 15 Mend | winged insect | orange wings, black veins, white dots |
| 11 | Dashprong | pronghorn | Gale | Spark | rare | fast | 50/75/35/90 | 6 Gale Storm, 11 | hoofed | white rump and throat bands, forked horns |
| 12 | Maskflick | black-footed ferret | Spark | Quartz bleed | epic | bleeder | 60/80/50/90 | 18 | long low quadruped | black bandit mask, black feet |
| 13 | Rumblehide | American bison | Quartz | Spark stun | legendary | tank/stunner | 90/85/90/55 | 17 Static Jolt, 10 Quartz Shatter | large quadruped | huge hump, dark shaggy mane |
| 14 | Slipwhisker | northern river otter | Brine | Quartz | common | damage (starter) | 60/60/45/60 | 7 Brine Splash, 9 | long low quadruped | sleek brown, thick tapered tail |
| 15 | Clingreed | green treefrog | Brine | Moss | common | catcher | 45/40/40/65 | 3 Moss Lash | amphibian | lime with white side stripe, toe pads |
| 16 | Blushbill | roseate spoonbill | Brine | Brine heal | uncommon | healer | 55/35/45/55 | 15 Mend, 16 Rally | wading bird | pink, spoon-shaped bill |
| 17 | Mailjaw | Florida gar | Brine | Quartz | rare | tank | 85/50/80/30 | 8 Brine Surge, 10 | fish | needle snout, diamond armour scales |
| 18 | Murkjaw | American alligator | Brine | Brine bleed | epic | bleeder | 85/85/75/35 | new Roll, 8 | lizard | armoured back ridges, broad snout |
| 19 | Sawgrass Ghost | Florida panther | Ember | Moss | legendary | fast | 80/90/70/90 | 2 Ember Burst, 4 | large quadruped | long tawny body, dark-tipped tail |
| 20 | Haypip | American pika | Quartz | Moss | common | catcher | 50/40/45/55 | 3 | small quadruped | round grey ball, carries a hay bundle |
| 21 | Whistlerock | yellow-bellied marmot | Quartz | Gale stun | common | stunner | 65/45/55/40 | new Whistle | small quadruped | sprawled on a rock, yellow belly |
| 22 | Rutcrown | elk | Moss | Quartz | uncommon | tank | 85/45/65/35 | 9, 4 | hoofed | huge branching antlers, pale rump |
| 23 | Cragram | bighorn sheep | Quartz | Quartz stun | rare | damage/stunner | 60/80/55/50 | new Butt, 10 | hoofed | massive curled horns |
| 24 | Ridgemaul | grizzly bear | Quartz | Quartz bleed | epic | tank | 85/85/70/40 | 18, 10 | large quadruped | shoulder hump, silver-tipped fur |
| 25 | Snowrender | wolverine | Ember | Quartz bleed | legendary | bleeder | 85/90/70/85 | 18, 14 Rend, 2 | long low quadruped | dark brown, pale side band |
| 26 | Duneskip | kangaroo rat | Gale | Moss | common | catcher | 45/40/40/70 | 5 | small quadruped | huge hind legs, long tufted tail |
| 27 | Sunsprint | greater roadrunner | Ember | Gale | common | fast | 50/60/35/85 | 1 Ember Jab, 5 | ground bird | crest, long straight tail, running pose |
| 28 | Scrubtusk | collared peccary | Ember | Quartz bleed | uncommon | damage/bleeder | 60/60/50/45 | 18 | hoofed | boxy and bristly, pale collar band |
| 29 | Glowsting | desert scorpion | Spark | Spark stun | rare | stunner | 50/60/60/65 | 17, 13 | arachnid | arched tail; glows cyan under UV |
| 30 | Mesashell | desert tortoise | Quartz | Moss heal | epic | tank/healer | 90/55/90/40 | 15, 16 | shelled | high brown dome, elephant-like legs |
| 31 | The Beaded Ember | Gila monster | Ember | Ember bleed | legendary | bleeder | 90/90/75/65 | new Fang, 2 | lizard | beaded orange-pink and black skin |
| 32 | Tundrabit | lemming | Moss | Gale | common | catcher | 50/40/45/50 | 3 | small quadruped | tiny round body, white in winter |
| 33 | Snowplume | ptarmigan | Gale | Quartz | common | tank | 75/35/65/40 | 5, 9 | ground bird | plump and white, red eye comb |
| 34 | Farwing | arctic tern | Gale | Brine | uncommon | fast | 45/55/35/90 | 5, 7 | flying bird | black cap, red bill, tail streamers |
| 35 | Wanderhorn | caribou | Gale | Quartz stun | rare | stunner/tank | 75/55/55/60 | new Butt, 6 | hoofed | huge uneven antlers, white neck mane |
| 36 | Tuftshade | Canada lynx | Spark | Quartz bleed | epic | bleeder | 60/85/45/90 | 18, 12 Spark Overload | large quadruped | black ear tufts, huge furry paws |
| 37 | Ironfleece | muskox | Quartz | Gale | legendary | tank | 90/80/90/60 | 6, 10 | large quadruped | long shaggy skirt, horn helmet |

### 6.1 Name clearance

On 2026-11-26 each of the 37 names got an exact-phrase web search, looking
for any use as a game creature, character, card or product. Results per
name are in [`data/name-clearance.csv`](data/name-clearance.csv).

- **32 clear:** no use found. Near-misses with different spellings (for
  example Regal Cloudwing in World of Warcraft, Rumblehorn in School of
  Dragons, Dashpong on itch.io) are listed in the CSV but don't collide.
- **3 replaced:**

  | Was | Problem | Now |
  | --- | --- | --- |
  | Burrowkin (prairie dog) | already a homebrew tabletop species (D&D Beyond, Daggerheart) | Yipmound |
  | Ripplepaw (river otter) | a fan-made Warriors cat character; "-paw" is that series' naming pattern | Slipwhisker |
  | Bugler (elk) | a dictionary word and a live US trademark for smoking tobacco | Rutcrown |

  The replacements were searched the same way and are clear.
- **2 noted but kept:** Sunsprint is also the name of a university's student
  solar-car race (not a game). Snowplume is close to the weather term "snow
  plume", so it's weakly distinctive.
- "Thundermane", an earlier candidate for the bison, is already a card name
  in Magic: The Gathering and was dropped before the draft.

This was a web screen, not a legal trademark search. Brand-new names can
also start being used later, so re-run the search right before
publishing.

**Learnsets** would follow one pattern: the reliable move of the species'
type at level 1, the signature-theme move at about level 4–8, the strong
move of its type at about 12–20, and an epic's or legendary's second
signature at 20–30. Writing them out belongs with the config change.

**Starters.** Proposed: Leafdart (Moss), Slipwhisker (Brine) and Crackleear
(Spark), one each from locations 0, 2 and 1. On the ring these form a
one-way cycle: Moss beats Brine, Brine beats Spark, Spark beats Moss, and
each is neutral against the third. The current trio (Ember, Moss, Gale) is
lopsided: Ember deals 2× to both others, Moss 2× to Gale, and Gale has no
edge on either. (Ember, Gale, Quartz) is the other clean cycle.

---

## 7. Moves

Every species can be built from the 18 current moves. Four **optional**
new moves would give more types a status move, so that a bison can stun or
an alligator can bleed with a move of a fitting type. They use only
existing move kinds and fields, shaped like Static Jolt (17) and Shard Gash
(18): damage, power 25, cost 2, accuracy 900,000.

| Proposed move | Type | Effect | Used by |
| --- | --- | --- | --- |
| Fang | Ember | bleed 400,000 | Ashrattle, The Beaded Ember |
| Roll | Brine | bleed 400,000 | Murkjaw |
| Butt | Quartz | stun 300,000 | Cragram, Wanderhorn |
| Whistle | Gale | stun 300,000 | Whistlerock |

An optional Moss-typed heal (for Regalwing and Mesashell) would only change
how the move looks. Heals don't use the type chart, so Mend works the same.

---

## 8. Locations

### 8.1 Per-location values (all placeholders)

Locations get harder from forest to arctic. Location 0 keeps its current
numbers, as spec A.4.6 asks. Every location keeps location 0's rarity
weights to start with (`weights_shallow` 700k/220k/70k/10k/0,
`weights_deep` 400k/300k/200k/90k/10k), since all five tiers are populated
everywhere. Bottom bonus is legendary ×2 at max depth (256) everywhere.

| id | Location | Home type | base_level | useful_depth | encounter_chance_ppm | Wild level at useful depth (chain 0) | Bottom bonus |
| ---: | --- | --- | ---: | ---: | ---: | ---: | --- |
| 0 | Eastern Hardwood Forest | Moss | 2 | 32 | 700,000 | 18 | legendary ×2 |
| 1 | Great Plains | Spark | 6 | 32 | 800,000 | 22 | legendary ×2 |
| 2 | Southern Swamp | Brine | 10 | 40 | 750,000 | 30 | legendary ×2 |
| 3 | High Rockies | Quartz | 14 | 48 | 550,000 | 38 | legendary ×2 |
| 4 | Desert Southwest | Ember | 18 | 56 | 500,000 | 46 | legendary ×2 |
| 5 | Arctic Tundra | Gale | 22 | 64 | 450,000 | 50 (capped from 54) | legendary ×2 |

The encounter chance follows the landscape: open plains, where herds are
easy to see, have the most encounters, and the sparse desert and arctic the
fewest. The arctic's wild level reaches the level cap (50) at its useful
depth, which the spec allows ("capped at `level_cap`"), but it may want
tuning.

### 8.2 Who lives where, by rarity tier

| Location | Common | Uncommon | Rare | Epic | Legendary |
| --- | --- | --- | --- | --- | --- |
| 0 Eastern Hardwood Forest | 1 Leafdart, 2 Pouchling, 3 Loamback | 4 Fernhart | 5 Glimmerwick | 6 Ashrattle | 7 Hollowmaw |
| 1 Great Plains | 8 Yipmound, 9 Crackleear | 10 Regalwing | 11 Dashprong | 12 Maskflick | 13 Rumblehide |
| 2 Southern Swamp | 14 Slipwhisker, 15 Clingreed | 16 Blushbill | 17 Mailjaw | 18 Murkjaw | 19 Sawgrass Ghost |
| 3 High Rockies | 20 Haypip, 21 Whistlerock | 22 Rutcrown | 23 Cragram | 24 Ridgemaul | 25 Snowrender |
| 4 Desert Southwest | 26 Duneskip, 27 Sunsprint | 28 Scrubtusk | 29 Glowsting | 30 Mesashell | 31 The Beaded Ember |
| 5 Arctic Tundra | 32 Tundrabit, 33 Snowplume | 34 Farwing | 35 Wanderhorn | 36 Tuftshade | 37 Ironfleece |

Roles available in each location:

| Location | tank | damage | fast | healer | catcher | stunner | bleeder |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0 Forest | Loamback | Hollowmaw | Leafdart | Fernhart | Pouchling | Glimmerwick | Ashrattle |
| 1 Plains | Rumblehide | Dashprong | Crackleear | Regalwing | Yipmound | Rumblehide | Maskflick |
| 2 Swamp | Mailjaw | Slipwhisker | Sawgrass Ghost | Blushbill | Clingreed | – | Murkjaw |
| 3 Rockies | Rutcrown, Ridgemaul | Cragram | – | – | Haypip | Whistlerock, Cragram | Snowrender |
| 4 Desert | Mesashell | Scrubtusk | Sunsprint | Mesashell | Duneskip | Glowsting | Scrubtusk, The Beaded Ember |
| 5 Arctic | Snowplume, Ironfleece | Tuftshade | Farwing | – | Tundrabit | Wanderhorn | Tuftshade |

The gaps are deliberate, so that what you bring matters: there's no wild
healer in the Rockies or the arctic, and no wild stunner in the swamp.

Each location's mix of types, for checking matchups: Forest Moss 5, Spark
1, Ember 1. Plains Spark 3, Gale 2, Quartz 1. Swamp Brine 5, Ember 1.
Rockies Quartz 4, Moss 1, Ember 1. Desert Ember 3, Gale 1, Spark 1, Quartz
1. Arctic Gale 3, Moss 1, Spark 1, Quartz 1. The swamp is the most
one-sided: a Moss or Gale party has an easy time there, so it may want a
second off-type species after simulation.

### 8.3 Visual clarity outside the ruleset

These changes are presentation only. None of them touches `config/` or
the ruleset hash:

- **Body plan per species** (skin data keyed by species id): small
  quadruped, long low quadruped, large quadruped, hoofed, shelled, serpent,
  lizard, amphibian, fish, ground bird, flying bird, wading bird, winged
  insect, arachnid. This is the most important change: the sprite generator
  would pick its silhouette from the body plan and keep type for colour and
  small accents (leaves, crystals, sparks).
- **Location backgrounds** keyed to the home type's hue, replacing the
  current tinted-cave look: canopy, grass horizon, waterline, scree, red
  rock and snowfield.
- **Labels**: the creature name plus, optionally, the real animal
  ("Leafdart · eastern gray squirrel") as a field guide line.

---

## 9. Needs a rule decision

Nothing above needs a new type or mechanic. These would, so they are
**not** assumed:

1. **A cold or ice type.** The arctic and the high mountains are mapped to
   Gale (wind, snow) and Quartz (ice, rock). A dedicated Frost type would be
   a 7th type and would change the ring. The prototype's six types are
   decided.
2. **Venom as its own status.** Shown as bleed here. A separate poison
   status would break "exactly two statuses" (decided).
3. **Dual types** (for example a bear that is both Moss and Quartz). Here
   the signature move carries the second element. Dual typing would change
   the damage formula.
4. **One species at different rarities in different places** (a coyote
   common on the plains but rare in the forest). Rarity is per species
   today, and a species has the same tier in every location. Per-location
   rarity would be a config schema change. This proposal avoids it by not
   sharing species between locations.

## 10. Open questions

1. **How many locations?** Six gives one home type each. Starting with four
   (forest, plains, swamp, desert) halves the content work.
2. **Roster size: 37, up from 14.** The spec's placeholder guideline is
   "about 14 species ... with 1 legendary", and this has six legendaries,
   one per location. Is that fine, or should some locations have no
   legendary tier (as Tidal Deep has today)?
3. **Shared species.** Should widespread animals (coyote, bobcat, golden
   eagle, black bear) appear in several locations? With per-species rarity
   they'd be the same tier everywhere.
4. **Real animal names on screen.** Show the real animal next to the
   original name, or only the original name?
5. **Starters.** Switch to the Moss/Brine/Spark cycle, use Ember/Gale/Quartz,
   or keep the current trio?
6. **Type names.** The types stay Ember, Moss, Gale, Brine, Quartz, Spark.
   The owner's example said "grass" for Moss. Type names are labels, so
   renaming any of them changes no rule.
7. **Alaska.** The arctic is 14.5% of US land but home to few people. Keep
   it, or use the Pacific Northwest rainforest instead?
8. **Tone.** Several legendaries are endangered in real life (Florida
   panther, black-footed ferret). Is that a welcome conservation note, or
   should legendaries only be apex animals?
9. **Name clearance.** Every name has had an exact-phrase web search
   (section 6.1), and the three collisions were replaced. That's a screen,
   not a legal trademark search. Should a USPTO search be done before
   anything ships?
10. **Population numbers.** A census-weighted ranking needs a GIS overlay of
    the EPA Level I layer with census data (one file download from EPA and
    one from the Census Bureau). Worth doing, or is area enough?

### What adopting it would change

- `config/prototype.json`: species, moves, locations and `starter_species`.
  This changes the ruleset hash. Record it in `docs/tuning-log.md`. The
  golden vectors keep their own frozen copy (`tests/vectors/ruleset.json`),
  so they don't move. Tests that use `config/prototype.json` and name
  species ids (the web and sim tests, for example) may need updating.
- `labels/prototype-labels.json`: new species, move and location names.
- `skin/`: a body-plan table and location backgrounds, then regenerated
  assets.
- A simulator pass over the six locations to tune base levels, encounter
  chances and the swamp's type mix.

---

## Sources

- USDA Forest Service, *Ecological Subregions of the United States*,
  Appendix 3 (province areas):
  <https://www.fs.usda.gov/land/ecosysmgmt/colorimagemap/images/app3.html>.
  Divisions and provinces:
  <https://www.fs.usda.gov/land/ecosysmgmt/colorimagemap/ecoreg1_divisions.html>.
  Map: Bailey, R. G.; Avers, P. E.; King, T.; McNab, W. H., eds. 1994.
  *Ecoregions and subregions of the United States* (map, 1:7,500,000).
  USDA Forest Service.
- US EPA, Ecoregions of North America (Level I names):
  <https://www.epa.gov/eco-research/ecoregions-north-america>, and
  Ecoregions: <https://www.epa.gov/eco-research/ecoregions>.
- Eastern Temperate Forests population (about 160 million, citing the CEC):
  <https://en.wikipedia.org/wiki/Eastern_Temperate_Forests>.
- Animal lists (National Park Service and US Fish and Wildlife Service) are
  in the table below.

[grsm]: https://www.nps.gov/grsm/learn/nature/animals.htm
[grsm-ff]: https://www.nps.gov/grsm/learn/nature/fireflies.htm
[shen]: https://www.nps.gov/shen/learn/nature/animals.htm
[wica]: https://www.nps.gov/wica/learn/nature/animals.htm
[badl]: https://www.nps.gov/badl/learn/nature/wildlife.htm
[tapr]: https://www.nps.gov/tapr/learn/nature/index.htm
[tapr-m]: https://www.nps.gov/tapr/learn/nature/mammals-of-the-preserve.htm
[ever]: https://www.nps.gov/ever/learn/nature/wildlife.htm
[ever-r]: https://www.nps.gov/ever/learn/nature/reptiles.htm
[ever-b]: https://www.nps.gov/ever/learn/nature/birds.htm
[bicy]: https://www.nps.gov/bicy/learn/nature/animals.htm
[romo]: https://www.nps.gov/romo/learn/nature/wildlife.htm
[romo-m]: https://www.nps.gov/romo/learn/nature/mammals.htm
[glac]: https://www.nps.gov/glac/learn/nature/animals.htm
[glac-m]: https://www.nps.gov/glac/learn/nature/mammals.htm
[sagu]: https://www.nps.gov/sagu/learn/nature/animals.htm
[jotr]: https://www.nps.gov/jotr/learn/nature/animals.htm
[bibe]: https://www.nps.gov/bibe/learn/nature/animals.htm
[dena]: https://www.nps.gov/dena/learn/nature/wildlife.htm
[gaar]: https://www.nps.gov/gaar/learn/nature/wildlife.htm
[anwr]: https://www.fws.gov/refuge/arctic

| Biome | Pages |
| --- | --- |
| Eastern forest | [GRSM animals][grsm], [GRSM fireflies][grsm-ff], [SHEN animals][shen] |
| Great Plains | [WICA animals][wica], [BADL wildlife][badl], [TAPR nature][tapr], [TAPR mammals][tapr-m] |
| Southern swamp | [EVER wildlife][ever], [EVER reptiles][ever-r], [EVER birds][ever-b], [BICY animals][bicy] |
| High Rockies | [ROMO wildlife][romo], [ROMO mammals][romo-m], [GLAC animals][glac], [GLAC mammals][glac-m] |
| Desert Southwest | [SAGU animals][sagu], [JOTR animals][jotr], [BIBE animals][bibe] |
| Arctic | [DENA wildlife][dena], [GAAR wildlife][gaar], [Arctic NWR][anwr] |

The pages were read on 2026-11-26. Several older NPS `animals.htm` URLs
(Everglades, Badlands, Rocky Mountain, Denali) now return 404, which is
why their `wildlife.htm` pages are cited instead.
