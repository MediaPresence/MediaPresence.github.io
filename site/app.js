// MediaPresence site — 共通スクリプト
window.MP_REPO_URL = "https://github.com/MediaPresence/MediaPresence.github.io";

(function () {
  var repo = (window.MP_REPO_URL || "").replace(/\/$/, "");
  var ok = repo && repo.indexOf("OWNER") < 0 && repo.indexOf("github.com/") > 0;
  document.querySelectorAll("[data-repo]").forEach(function (a) {
    if (ok) {
      a.href = repo + a.getAttribute("data-repo");
    } else {
      a.setAttribute("title", "リポジトリURL未設定");
      a.addEventListener("click", function (e) { e.preventDefault(); });
    }
  });
  var notice = document.getElementById("repoNotice");
  if (!ok && notice) notice.style.display = "block";
})();

(function () {
  var btn = document.getElementById("menuBtn");
  var links = document.getElementById("navLinks");
  if (btn && links) {
    btn.addEventListener("click", function () {
      var open = links.classList.toggle("open");
      btn.setAttribute("aria-expanded", open ? "true" : "false");
      btn.textContent = open ? "✕" : "☰";
    });
    links.querySelectorAll("a").forEach(function (a) {
      a.addEventListener("click", function () {
        links.classList.remove("open");
        btn.setAttribute("aria-expanded", "false");
        btn.textContent = "☰";
      });
    });
  }
})();

document.querySelectorAll(".tab").forEach(function (b) {
  b.addEventListener("click", function () {
    document.querySelectorAll(".tab").forEach(function (x) { x.classList.remove("active"); });
    document.querySelectorAll(".panel").forEach(function (x) { x.classList.remove("active"); });
    b.classList.add("active");
    var el = document.getElementById(b.dataset.t);
    if (el) el.classList.add("active");
  });
});

(function () {
  var bar = document.getElementById("progress");
  var top = document.getElementById("toTop");
  function update() {
    var h = document.documentElement.scrollHeight - window.innerHeight;
    var p = h > 0 ? (window.scrollY / (h / 100)) : 0;
    if (bar) bar.style.width = p + "%";
    if (top) top.classList.toggle("show", window.scrollY > 420);
  }
  window.addEventListener("scroll", update, { passive: true });
  update();
  if (top) top.addEventListener("click", function () { window.scrollTo(0, 0); });
})();
