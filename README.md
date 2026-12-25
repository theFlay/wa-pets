# What can I keep in WA?

A browsable guide to what you're allowed to keep in Western Australia, built from the official lists. Live at https://theflay.github.io/wa-pets/

Main tabs, each with subcategories:

- **Reptiles, frogs & birds**: all 156 native animals DBCA approves under the pet keeper's licence (licence categories A, B and C), plus every amphibian, reptile and bird on the WA Organism List
- **Mammals**, **Plants**: every entry on the WA Organism List with its status, plus a hobby guide that grows automatically
- **Fungi & microbes**: every entry on the WA Organism List with its status
- **Aquatic**: a hobby guide to fish, crayfish, shrimp and snails, plus WA's noxious and high-risk fish lists and the national Live Import List
- **Insects & spiders**: a hobby guide to ants, beetles, stick insects, roaches, spiders and scorpions, plus every invertebrate on the WA Organism List

Pick your state or territory at the top. WA has the fullest coverage (pests, plants and fish); every other state has its native animal keeping lists loaded so far. See [docs/STATES.md](docs/STATES.md) for exactly what's loaded and what's missing.

## Sources

- DBCA pet keeper's licence guidelines, Appendix 1 (Biodiversity Conservation Regulations 2018)
- DPIRD's [WA Organism List](https://www.dpird.wa.gov.au/online-tools/western-australian-organism-list/) (Biosecurity and Agriculture Management Act 2007)
- WA noxious fish list (Fish Resources Management Regulations 1995, Schedule 5) and DPIRD's high-risk non-endemic fish list
- The Live Import List, Part 1 (EPBC Act 1999)

Statuses are worked out automatically from those lists, which are re-downloaded every week. Hobby guide cards marked "Unchecked" were collected automatically and haven't been reviewed by a person yet. Always confirm with DPIRD or DBCA before buying or importing anything.

Photos: Wikipedia / Wikimedia Commons contributors under Creative Commons licences. Each card links to its photo's credit page.

The hobby guides grow by themselves: a scheduled script picks species that some state lets you keep, reads their Wikipedia summary and adds a card marked **🤖 Unchecked**, with the summary credited to Wikipedia (CC BY-SA 4.0). A species with no usable article gets a basic card marked **Few details yet**, which is filled in later if an article turns up. Only photos hosted on Wikimedia Commons are used. Cards become **✔ Verified** once someone confirms them through a suggestion.

## Contributing

Every card and list row has a **Suggest an edit** link. It opens a short GitHub form (you need a free GitHub account) for corrections, status reports with evidence, new species, better photos, keeping experience, or confirming a card is right.

Suggestions are reviewed first. When the maintainer adds the `approved` label, an Action adds it to the site as a community note (or a new card, or a verified badge) and closes the suggestion with a link. Community notes sit beside the official status; they never replace it.

## How it's built

See [src/README.md](src/README.md).
