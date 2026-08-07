---
slug: "testing/screenshot-annotator"
description: "Annotate focus areas on test screenshots and output highlighted evidence images that are easy to read in Jira"
---

# Skill: Screenshot Annotator

Ensure `workflows/test-artifact-and-jira-conventions.workflow.md` has been loaded. If it has not yet been loaded in the current task, read it first and follow its common Jira writing, card-linking, and evidence conventions.

## Trigger Conditions

- The execution result needs screenshots uploaded to a Jira test card.
- A single screenshot contains multiple information points and the user may not be able to see the assertion focus quickly.
- A defect ticket or test card needs to emphasize a specific button, status, field, or error message.

## Goal

Without altering the original screenshot, generate an annotated screenshot that:

1. Uses highlight boxes to mark the focus areas.
2. Adds a short label to each area.
3. Adds a short note at the bottom of the image explaining why each highlighted area matters.

## Input Convention

First generate a JSON file that describes the focus areas on the screenshot.
The example below intentionally keeps literal Chinese UI anchors such as `已选择数量` and `批量通过按钮`, because they may be the exact strings visible in the screenshot:

```json
{
  "title": "PROJ-123 batch selection issue",
  "subtitle": "Highlight the unchanged selected count and the still-disabled bulk action button",
  "focusAreas": [
    {
      "x": 118,
      "y": 640,
      "width": 220,
      "height": 60,
      "label": "已选择数量",
      "detail": "The UI still shows 0 items after clicking the list checkbox"
    },
    {
      "x": 860,
      "y": 630,
      "width": 260,
      "height": 72,
      "label": "批量通过按钮",
      "detail": "The button remains disabled after selection"
    }
  ]
}
```

Field descriptions:

- `title`: optional title shown at the top of the image.
- `subtitle`: optional supplemental note shown at the top.
- `focusAreas`: at least one focus area.
- `x/y/width/height`: pixel coordinates with the top-left corner of the original image as the origin.
- `xPct/yPct/widthPct/heightPct`: percentage coordinates in the range `0-100`, suitable for reuse across different resolutions.
- `label`: the short title for that area.
- `detail`: optional explanation of why that area matters.
- `color`: optional custom highlight color.

## Tool Calls

```json
focus_template(image_path="<source-screenshot>", count=2, units="percent", title="<text>", subtitle="<text>")
image_annotator(image_path="<source-screenshot>", title="<text>", subtitle="<text>", focus_areas=[
  {"xPct": 10, "yPct": 20, "widthPct": 30, "heightPct": 15, "label": "Area 1", "detail": "Why this matters"}
])
```

It is recommended to use `focus_template` first to read the image size and generate a template, then adjust the rectangle coordinates. This avoids writing the full JSON from scratch. `units="percent"` generates a percentage-based coordinate template suitable for reuse across resolutions.

Do not use the raw template output directly. `focus_template` only creates placeholder boxes with labels like `Focus 1`; before calling `image_annotator`, replace placeholders with real labels, real assertion notes, and reviewed coordinates.

If `output_path` is omitted in `image_annotator`, it defaults to writing `*-annotated.png` in the same directory as the original file.

## Usage Principles

1. Preserve the original image and output the annotated image separately.
2. Mark only the 1 to 4 most important regions; do not fill the entire image with markup.
3. Keep labels short and explanations concrete. Prioritize assertion points and abnormal points.
4. Never keep placeholder labels such as `Focus 1/2/3` or placeholder notes such as `补充这里为什么是关注重点。` in a final annotated screenshot.
5. If the goal is to prove the expected result is correct, write the result in the label. If the goal is to prove a defect exists, write the abnormal symptom in the label.
6. When uploading to Jira, prefer attaching the annotated version first. If there may be dispute, also attach the original image.
7. If the screenshot may be reused across different resolutions, prefer a percentage-coordinate template.

## Recommended Output Paths

- Original image: `tests/generated/artifacts/<issue>/<case-id>-<scenario-slug>.png`
- Annotated image: `tests/generated/artifacts/<issue>/<case-id>-<scenario-slug>-annotated.png`

## Example Flow

1. Obtain the original screenshot after the Playwright run.
2. Read the screenshot and confirm the most important focus points.
3. Generate the focus JSON file.
4. Call `image_annotator` to generate the annotated image.
5. Upload the annotated image to the Jira test card or Bug.

## Learning Feedback

If a project repeatedly uses the same types of screenshot focus points, for example `审批状态标签` (approval status badge), `底部批量操作区` (bottom bulk-action area), or `错误提示弹窗` (error-message modal), persist that experience into `knowledge/{project}/ui-patterns.md` or `test-patterns.md` so it can be reused directly later.
