"use strict";

const year = document.querySelector("#year");
const time = document.querySelector("#local-time");
const dialog = document.querySelector("#note-dialog");
const openNote = document.querySelector("#open-note");
const message = document.querySelector("#note-message");
const notes = [
  "不管今天过得怎样，\n都记得给自己留一点温柔。\n你已经做得很好啦。",
  "不必把每一天都过得闪闪发光。\n偶尔躲在自己的小世界里，\n安安静静地充个电，也很好。",
  "愿你今天能遇见一件小小的好事。\n如果还没有，\n就让这张小纸条先替好运来敲门。",
  "慢慢走也没有关系。\n花有花的季节，\n你也会有自己的好时光。"
];
let noteIndex = 0;
function updateTime() {
  const now = new Date();
  const clock = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Shanghai", hour: "2-digit", minute: "2-digit", hour12: false
  });
  time.textContent = `${clock.format(now)} · CST`;
  year.textContent = new Intl.DateTimeFormat("en", {
    timeZone: "Asia/Shanghai", year: "numeric"
  }).format(now);
}
updateTime();
setInterval(updateTime, 30000);

if (typeof dialog.showModal === "function") {
  openNote.hidden = false;
  openNote.addEventListener("click", () => dialog.showModal());
  dialog.addEventListener("click", (event) => {
    if (event.target !== dialog) return;
    const rect = dialog.getBoundingClientRect();
    if (event.clientX < rect.left || event.clientX > rect.right ||
        event.clientY < rect.top || event.clientY > rect.bottom) dialog.close();
  });
  document.querySelector("#another-note").addEventListener("click", () => {
    noteIndex = (noteIndex + 1) % notes.length;
    message.textContent = notes[noteIndex];
  });
}
