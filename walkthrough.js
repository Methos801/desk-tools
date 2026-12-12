const $ = (id) => document.getElementById(id);
const examples = [
  {
    question: "Does the README use the current export flag?",
    request:
      "Use review-work to compare the README example with the current command help. Quote both lines, suggest the smallest correction and tell me what still needs to be tested. Leave the files unchanged.",
    sources: [
      ["README.md · v1 · line 8", "<code>parcel-export <mark>--out</mark> parcels.csv</code>"],
      ["Help · v2 · line 3", "<code>parcel-export <mark>--output</mark> FILE</code>"],
    ],
    change: [
      0,
      "README.md · draft v2 · line 8",
      "<code>parcel-export <mark>--output</mark> parcels.csv</code>",
    ],
    before: [
      "Correction needed",
      "The flags differ.",
      "The README uses “--out”. The current help lists “--output”. Use the documented flag in the example.",
      "The excerpt doesn’t say whether the old flag still works.",
      "README.md v1, line 8 uses --out. Help v2, line 3 lists --output. Draft the one-line correction and test the example before publishing.",
    ],
    after: [
      "Text matches",
      "The example uses the documented flag.",
      "The draft now uses “--output” and keeps the original filename. The two passages agree.",
      "A text comparison cannot confirm that the command runs.",
      "README.md draft v2, line 8 matches Help v2, line 3 on --output. Test the command in a scratch folder and check the resulting CSV before publishing.",
    ],
    hint: "See how the handoff changes when the wording matches.",
    action: "Show corrected draft",
    reset: "Restore original text",
  },
  {
    question: "Can we confirm the new pickup time?",
    request:
      "Use compare-materials to check the schedule against the change request. Which details are approved? Quote the records that establish them and draft one question for dispatch about anything still open.",
    sources: [
      ["Dispatch schedule · rev 3 · row 6", "“Pickup at <mark>9 a.m.</mark> at the east gate.”"],
      [
        "Shift note · draft · line 2",
        "“Please move pickup to <mark>11 a.m.</mark> Pending dispatch approval.”",
      ],
    ],
    change: [
      1,
      "Dispatch approval · rev 4 · row 6",
      "“Approved by dispatch. Pickup moves to <mark>11 a.m.</mark> at the east gate, replacing row 6 of rev 3.”",
    ],
    before: [
      "Approval missing",
      "The east gate is confirmed.",
      "The 9 a.m. schedule is still in effect. The note requests 11 a.m. but does not establish that dispatch agreed.",
      "Keep the location. Ask dispatch for the approved change.",
      "Schedule rev 3, row 6 confirms the east gate at 9 a.m. Shift note draft, line 2 requests 11 a.m. Ask dispatch for approval before announcing a change.",
    ],
    after: [
      "Change supported",
      "Dispatch approved 11 a.m.",
      "The approval explicitly replaces row 6 of the previous schedule. The east gate stays the same.",
      "The approval establishes the time. Notification is a separate step.",
      "Dispatch approval rev 4, row 6 replaces schedule rev 3, row 6. Pickup is at 11 a.m. at the east gate. Prepare the update for the coordinator to send.",
    ],
    hint: "Replace the draft request with an approved revision.",
    action: "Show dispatch approval",
    reset: "Restore draft request",
  },
  {
    question: "Can the team close the supplier review?",
    request:
      "Use checkpoint-handoff to compare the review checklist with the progress log. Name the completed checks, identify any open item and give the next reviewer a source and an action. Return the handoff in chat and leave the status unchanged.",
    sources: [
      [
        "Review checklist · v2 · item 4",
        "“Before closing, verify <mark>price, delivery and warranty</mark> against the signed offer.”",
      ],
      [
        "Review log · rev 5 · entry 12",
        "“Price and delivery checked. <mark>Warranty still open.</mark> Sam to check page 6.”",
      ],
    ],
    change: [
      1,
      "Review log · rev 6 · entry 13",
      "“Price and delivery checked. Sam <mark>verified the warranty</mark> against page 6 of the signed offer.”",
    ],
    before: [
      "One check open",
      "Leave the review open.",
      "The log accounts for price and delivery. The checklist also requires a warranty check, and Sam still needs to record it.",
      "The next reviewer can start on page 6 without repeating the other two checks.",
      "Checklist v2, item 4 requires three checks. Review log rev 5, entry 12 confirms price and delivery. Sam should verify the warranty on page 6 of the signed offer and record the result.",
    ],
    after: [
      "Ready for sign-off",
      "All three checks are recorded.",
      "The updated log records Sam’s warranty check as well as the earlier price and delivery checks. The team lead can now decide whether to close the review.",
      "The log records completion. It does not quote the warranty terms.",
      "Checklist v2, item 4 is covered by review log rev 6, entry 13. Sam checked the warranty against page 6 of the signed offer. Send the completed checklist to the team lead for sign-off.",
    ],
    hint: "See what changes when the last reviewer reports back.",
    action: "Show completed check",
    reset: "Restore open check",
  },
];
let selected = 0,
  changed = false,
  revision = 0;
function show() {
  revision++;
  const entry = examples[selected],
    a = changed ? entry.after : entry.before;
  $("docs").setAttribute("aria-pressed", selected === 0);
  $("time").setAttribute("aria-pressed", selected === 1);
  $("lead").setAttribute("aria-pressed", selected === 2);
  $("request").textContent = entry.request;
  $("question").textContent = entry.question;
  $("quotes").classList.toggle("ready", changed);
  $("quotes").innerHTML = entry.sources
    .map(([label, quote], i) => {
      if (changed && i === entry.change[0]) [, label, quote] = entry.change;
      return (
        '<div class="record"><div class="source"><span class="num">0' +
        (i + 1) +
        "</span>" +
        label +
        "</div><p>" +
        quote +
        "</p></div>"
      );
    })
    .join("");
  $("status").classList.toggle("ok", changed);
  ["status", "title", "explain", "limit", "handoff"].forEach((id, i) => ($(id).textContent = a[i]));
  $("hint").textContent = changed
    ? "Return to the first version to compare the findings."
    : entry.hint;
  $("toggle").textContent = changed ? entry.reset : entry.action;
  $("copy").textContent = "Copy handoff";
}
const roles = ["developers", "operations", "team-leads"];
const controls = ["docs", "time", "lead"];
function selectCase(index) {
  selected = index;
  changed = false;
  show();
}
function followLink() {
  const index = roles.indexOf(location.hash.slice(1));
  if (index >= 0) selectCase(index);
}
controls.forEach((id, i) => {
  $(id).onclick = () => {
    if (selected !== i) selectCase(i);
    history.replaceState(null, "", "#" + roles[i]);
  };
});
window.addEventListener("hashchange", followLink);
$("toggle").onclick = () => {
  changed = !changed;
  show();
};
$("copy").onclick = async () => {
  const n = revision;
  try {
    await navigator.clipboard.writeText($("handoff").textContent);
    if (n === revision) $("copy").textContent = "Copied ✓";
  } catch {
    if (n !== revision) return;
    const selection = window.getSelection();
    selection.selectAllChildren($("handoff"));
    $("copy").textContent = "Selected · Copy manually";
  }
};
show();
followLink();
$("walkthrough").hidden = false;
