# Dispatch monitor design

A truck and a dotted route sit beside the dispatcher's shift controls. A fixed navigation rail keeps the queue visible while the main area shows the day's dispatch ledger. The route, truck and lane-stripe mark identify a transport desk before the title is read.

## Typography and color

Use [Barlow Condensed](https://fonts.google.com/specimen/Barlow+Condensed) for compact route-board headings and [Source Sans 3](https://fonts.google.com/specimen/Source+Sans+3) for legible multilingual records when installed locally. Fall back to Segoe UI and sans-serif. Keep typography offline.

The night cab color #102635 anchors the rail, reflective orange #fdac52 signals queue counts and paper gray #f3f6f8 frames the ledger. CSS variables control dark mode. Reserve red for stops and danger controls.

## Layout and motion

Keep the last 24 hours wider than health details on desktop. Collapse health below metrics, then move navigation behind Menu. Tables scroll inside their own containers. At 320, 768, 1024 and 1440 px keep the page within the viewport, let text wrap and provide 44 px controls. Brief hover feedback identifies actionable rows and buttons. Disable motion when reduced motion is requested. Status changes appear immediately without timelines.
