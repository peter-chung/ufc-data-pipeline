# Building the UFC Explorer dashboard in Tableau Public

A step-by-step guide to the [Tableau Public](https://public.tableau.com) dashboard built on this pipeline's data. It assumes no Tableau experience: each concept is explained the first time it comes up.

The data comes from a Google Sheet that the pipeline refreshes every night (see [Tableau feed](../README.md#tableau-feed)). It has two tabs:

| Tab | One row per | Use it for |
|---|---|---|
| **Fights** | fight since 2001 | events, locations, methods, timing, model predictions |
| **Fighter Fights** | fighter per fight | anything per fighter (career rates, win %) |

Plan on **3–5 hours** for a first build. Save often (**File → Save to Tableau Public**, or Ctrl+S once it's saved).

**What you'll build:** one dashboard, *UFC Explorer*, with five views and shared filters.

```
┌──────────────────────────────────────────────────────────────┐
│ UFC Explorer                    [Years ▭▭▭] [Weight class ▾] │
│ [ Fights ]  [ Events ]  [ Finish rate ]  [ Avg fight length ]│
├──────────────────────────────┬───────────────────────────────┤
│  Where the UFC fights (map)  │  How fights end, by year      │
├──────────────────────────────┼───────────────────────────────┤
│  Weight classes  [Metric ▾]  │  Fighter styles (scatter)     │
└──────────────────────────────┴───────────────────────────────┘
```

---

## 0. Set up

1. Create a free account at [public.tableau.com](https://public.tableau.com).
2. Install **Tableau Public** (the desktop app) from the same site, and sign in.
3. You'll need the Google account that can see the Sheet. Ask for view access if it isn't yours.

**Two ideas to know before starting:**
- **Dimensions vs measures.** In the **Data** pane on the left:
  - **Dimensions** (blue) are things you group by, like *Weight Class* or *Country*.
  - **Measures** (green) are numbers Tableau adds up or averages, like *Fight Minutes*.
  - Blue pills on a shelf split the view into categories; green pills draw axes.
- **Shelves.** You build a chart by dragging fields onto the **Columns** and **Rows** shelves (the chart's x and y) and onto the **Marks** card (Color, Size, Label, Detail, Tooltip).

---

## 1. Connect to the data

1. On the start screen, under **Connect → To a Server**, choose **Google Sheets**. Sign in with Google and pick the FyteCenter Tableau sheet.
2. On the **Data Source** page, drag the **Fights** tab onto the canvas.
3. Drag the **Fighter Fights** tab next to it. Tableau draws a line between them: this is a **relationship**. Click the line and check it joins on **Fight ID** on both sides. Tableau usually picks this itself, because both tables have a Fight ID column.
   > A relationship tells Tableau how the two tables connect, without merging them into one wide table. Each view then reads each table at its natural level, so fight counts aren't doubled by the two fighters per fight. This is Tableau's recommended way to model several tables.
4. Check that **Event Date** has a calendar icon (a date). If it shows `Abc` or `#`, click the icon and choose **Date**.
5. Click **Sheet 1** at the bottom to start building.

### Geographic roles (for the map)
In the Data pane, under **Fights**, right-click each field and choose **Geographic Role**:
- **Country** → *Country/Region*
- **State** → *State/Province*
- **City** → *City*

A small globe appears on each field. Then select all three (Ctrl-click), right-click, and choose **Hierarchy → Create Hierarchy**. Name it *Location* and order it Country, then State, then City. The hierarchy lets Tableau place cities correctly: there's more than one Las Vegas or Perth in the world.

---

## 2. Calculated fields

A **calculated field** is a new column defined by a formula. Create each one with **Analysis → Create Calculated Field**, name it as shown, and paste in the formula.

**In Fights: one 1-or-0 flag per finish method.** Averaging a 1/0 flag gives a rate, which is a standard Tableau technique. Fights that ended in a DQ or "Other" get no value (null), so they don't skew the rates.

`Is Finish`
```
IF [Method] = "KO/TKO" OR [Method] = "Submission" THEN 1
ELSEIF [Method] = "Decision" THEN 0
END
```

`Is KO`
```
IF [Method] = "KO/TKO" THEN 1
ELSEIF [Method] = "Submission" OR [Method] = "Decision" THEN 0
END
```

`Is Submission`
```
IF [Method] = "Submission" THEN 1
ELSEIF [Method] = "KO/TKO" OR [Method] = "Decision" THEN 0
END
```

`Is Decision`
```
IF [Method] = "Decision" THEN 1
ELSEIF [Method] = "KO/TKO" OR [Method] = "Submission" THEN 0
END
```

`Finish Rate`
```
AVG([Is Finish])
```

**The metric switch (a parameter).** A **parameter** is a value the viewer chooses, such as a dropdown, that formulas can read.
1. In the Data pane, click the ▾ at the top and choose **Create Parameter**.
2. Name it **Metric**, with Data type *String* and Allowable values *List*.
3. Add four values: `Finish rate`, `KO/TKO rate`, `Submission rate`, `Decision rate`.

Then create:

`Selected Rate`
```
CASE [Metric]
WHEN "Finish rate" THEN AVG([Is Finish])
WHEN "KO/TKO rate" THEN AVG([Is KO])
WHEN "Submission rate" THEN AVG([Is Submission])
WHEN "Decision rate" THEN AVG([Is Decision])
END
```

**In Fighter Fights: career numbers per fighter (LOD expressions).** A **Level of Detail (LOD) expression** computes a value at a level you choose, whatever the chart shows. `{FIXED [Fighter ID] : …}` means "work this out once per fighter, across all their fights". These calculations give each dot on the scatter a fighter's *career* rates.

`Career Minutes`
```
{FIXED [Fighter ID] : SUM([Fight Minutes])}
```

`Landed per Min`
```
{FIXED [Fighter ID] : SUM([Sig Strikes Landed])} / [Career Minutes]
```

`Absorbed per Min`
```
{FIXED [Fighter ID] : SUM([Sig Strikes Absorbed])} / [Career Minutes]
```

`Career Fights`
```
{FIXED [Fighter ID] : COUNTD([Fight ID])}
```

`Career Win %`
```
{FIXED [Fighter ID] : SUM(IF [Result] = "Win" THEN 1 ELSE 0 END)} / [Career Fights]
```

> FIXED calculations ignore ordinary filters, so a fighter's career rates stay the same when you filter to a year. Filters still decide *which* fighters appear. To make FIXED values respond to a filter, right-click that filter and choose **Add to Context**. That's worth knowing for interviews.

**Number formats.** Right-click each rate field (Finish Rate, Selected Rate, Career Win %), choose **Default Properties → Number Format → Percentage**, and set 0 decimals. Do the same for the per-minute fields with **Number (Custom)** and 1 decimal.

---

## 3. The five views

Rename each sheet by double-clicking its tab at the bottom.

### 3a. Headline numbers (four small sheets)
Each is a single big number, often called a "BAN".
1. **Fights:** drag **Fights (Count)** (Tableau adds this count field for each table) onto **Text** on the Marks card.
2. **Events:** create `Events` = `COUNTD([Event Name])`, then drag it onto **Text**.
3. **Finish rate:** drag **Finish Rate** onto **Text**.
4. **Avg fight length:** drag **Fight Minutes** onto **Text**, then right-click it → **Measure → Average**. Format it with 1 decimal and the suffix ` min`.

For each, click **Text** on the Marks card and make the number large (about 28 pt, bold). Put the label in the sheet's title: double-click the title and type, for example, *Fights*.

### 3b. Where the UFC fights (map)
1. Double-click **City**. Tableau draws a map, because of the geographic role.
2. Drag **Country** and **State** onto **Detail** too, so each city is placed correctly.
3. Drag **Fights (Count)** onto **Size**, so bigger bubbles mean more fights.
4. Drag **Finish Rate** onto **Color**. Click Color and pick a two-colour palette, such as *Orange-Blue Diverging*.
5. Drag **Event Name** onto **Tooltip**, right-click it → **Measure → Count (Distinct)** to show the number of events.
6. If Tableau reports "N unknown" in the bottom-right, click it → **Edit Locations** and fix the few cities it couldn't place.

**Tooltip:** click **Tooltip** on the Marks card and rewrite the text so it reads like a sentence, for example:
`<City>, <Country>: <CNT(Fights)> fights, <Finish Rate> finished`.

### 3c. How fights end, by year (lines)
1. Drag **Event Date** onto **Columns**. Right-click it and choose the green **YEAR** option (the second one, "continuous"), which draws a continuous time axis.
2. Drag **Fights (Count)** onto **Rows**.
3. Drag **Method** onto **Color**. Then drag **Method** onto **Filters** and keep only *KO/TKO*, *Submission* and *Decision*.
4. **Turn counts into shares:** right-click the **Rows** pill → **Quick Table Calculation → Percent of Total**. Right-click it again → **Compute Using → Method**.
   > A **table calculation** works on the numbers already in the chart, after Tableau has aggregated them. Here it divides each method's count by that year's total, so the three lines add up to 100% each year.
5. Set colours that match the site: Decision blue `#257de0`, KO/TKO orange `#f47230`, Submission aqua `#00b894`. Click **Color → Edit Colors**.

### 3d. Weight classes (bars with a metric switch)
1. Drag **Weight Class** onto **Rows** and **Selected Rate** onto **Columns**.
2. Sort the bars from highest to lowest with the sort button in the toolbar.
3. Right-click the **Metric** parameter in the Data pane → **Show Parameter**. A dropdown appears, and the bars change with it.
4. **Average line:** right-click the horizontal axis → **Add Reference Line**, with Scope *Entire Table*, Value *Selected Rate, Average*, and Label *Value*.
5. Drag **Fights (Count)** onto **Tooltip**, so viewers see each division's sample size.
6. Make the chart title show the selected metric: double-click the title, then **Insert → Parameters.Metric**, for example "<Parameters.Metric> by weight class".

### 3e. Fighter styles (scatter)
This uses **Fighter Fights** fields.
1. Drag **Landed per Min** onto **Columns** and **Absorbed per Min** onto **Rows**. Right-click each pill and choose **Measure → Average**.
2. Drag **Fighter ID** onto **Detail**, which gives one dot per fighter, and **Fighter** onto **Tooltip**.
3. **Only established fighters:** drag **Career Fights** onto **Filters**. When Tableau asks how to aggregate it, choose **All values**, then set the range's minimum to **5**.
4. Drag **Career Win %** onto **Color**, average it, and use a diverging palette centred at 50%: **Color → Edit Colors → Advanced → Center: 0.5**.
5. **Find a fighter:** right-click the **Fighter** pill on the Marks card → **Show Highlighter**. A search box appears, and typing a name lights that dot up.
6. **Reading it:** bottom-right means a fighter lands a lot and absorbs little. Add two **reference lines** at each axis's average (right-click the axis → Add Reference Line → Average) to split the chart into four quadrants.

---

## 4. The dashboard

1. Click the **New Dashboard** icon at the bottom.
2. **Size:** in the Dashboard pane, set **Size** to *Fixed size*, 1200 × 900. That works well on Tableau Public.
3. **Layout:** drag **Horizontal** and **Vertical** containers from **Objects** to make the layout in the sketch at the top. Containers keep the views aligned when you resize them.
   - **Top:** a **Text** object with the title, *UFC Explorer*, and a subtitle with the source: "Every UFC fight since 2001 · data refreshed nightly from UFC Stats".
   - **Next row:** the four headline sheets, side by side in a horizontal container.
   - **Middle row:** the map and the lines.
   - **Bottom row:** the weight-class bars and the scatter.
4. **Shared filters:**
   - On any sheet, drag **Event Date** (from Fights) onto **Filters**, choose **Range of Dates**, then OK. Right-click the filter → **Show Filter** to get a date-range slider.
   - Drag **Weight Class** onto **Filters** (keep all values) and show it. In its ▾ menu, choose **Multiple Values (dropdown)**.
   - For each filter, in its ▾ menu choose **Apply to Worksheets → All Using This Data Source**. Both tables form one data source through the relationship, so every view responds, including the scatter.
   - On the dashboard, the filters appear on the right. Drag them up beside the title.
5. Remove legends you don't need, so each view's colours are explained once.

### Actions (click to filter)
**Dashboard → Actions → Add Action**:
- **Filter: map → everything.** Source sheet *map*, Run action on *Select*, Target sheets *all others*. Set *Clearing the selection will* to **Show all values**. Clicking a city now filters the dashboard to that city's fights.
- **Filter: weight class → everything.** The same, with the bars as the source.
- **Highlight: scatter.** Source and target *scatter*, Run on *Hover*, Target highlighting on **Fighter**.

> Tell viewers they can click: add a small line under the title, "Click a city or a weight class to filter; click again to reset".

### Phone layout
In the Dashboard pane, click **Device Preview → Phone → Add Phone Layout**. Tableau stacks the views. Drag them into a sensible order (headline numbers, lines, bars, map, scatter) and remove anything too cramped.

---

## 5. Publish

1. Give the workbook a name: **File → Save to Tableau Public As**, then *UFC Explorer*.
2. When asked about the Google Sheets data, tick **Keep this data in sync**. Tableau Public then refreshes from the Sheet daily, so the dashboard updates itself as the pipeline adds fights.
3. On your Tableau Public profile:
   - Add a description: "Interactive dashboard of every UFC fight since 2001. Data scraped nightly by my pipeline (Python → BigQuery → dbt → Google Sheets)."
   - Link to [fyte-center.vercel.app](https://fyte-center.vercel.app) and the GitHub repos.
   - Set the dashboard as the default view.
4. Send me the link and I'll add it to the site, the READMEs and your portfolio.

---

## What this shows (for your resume and interviews)

| Skill | Where |
|---|---|
| Connecting to a live source with a scheduled refresh | Google Sheets connection, "Keep data in sync" |
| Data modelling with relationships | Fights ↔ Fighter Fights on Fight ID |
| Calculated fields and 1/0 flags for rates | Is Finish, Is KO, … |
| **LOD expressions** | Career rates with `{FIXED [Fighter ID] : …}` |
| **Table calculations** | Percent of total by year |
| **Parameters** | The Metric switch, which also drives the chart title |
| Geographic analysis | Geographic roles, location hierarchy, map |
| Reference lines and sorting | Average lines on the bars and the scatter |
| Dashboard actions | Filter on click, highlight on hover, highlighter search |
| Dashboard design | Containers, headline numbers, shared filters, phone layout |

**Resume line:** *"Built an interactive Tableau Public dashboard on 8,700+ UFC fights, fed nightly by my own data pipeline, using LOD expressions, table calculations, parameters and dashboard actions."*
