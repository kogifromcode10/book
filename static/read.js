// 글자 크기랑 테마 바꾸기
var fontSize = 18;
var theme = "light";

// 저장된거 불러오기
if (localStorage.getItem("fontSize")) {
    fontSize = parseInt(localStorage.getItem("fontSize"));
}
if (localStorage.getItem("theme")) {
    theme = localStorage.getItem("theme");
}

function apply() {
    var text = document.getElementById("text");
    var body = document.getElementById("body");

    text.style.fontSize = fontSize + "px";
    text.style.lineHeight = "1.8";

    if (theme == "dark") {
        body.style.backgroundColor = "#181818";
        body.style.color = "#ffffff";

        text.style.color = "#ffffff";
    } else if (theme == "sepia") {
        body.style.backgroundColor = "#f4ecd8";
        body.style.color = "#333333";

        text.style.color = "#333333";
    } else {
        body.style.backgroundColor = "#ffffff";
        body.style.color = "#111111";

        text.style.color = "#111111";
    }
}

function bigger() {
    fontSize = fontSize + 2;
    localStorage.setItem("fontSize", fontSize);
    apply();
}

function smaller() {
    fontSize = fontSize - 2;
    localStorage.setItem("fontSize", fontSize);
    apply();
}

function changeTheme() {
    if (theme == "light") {
        theme = "sepia";
    } else if (theme == "sepia") {
        theme = "dark";
    } else {
        theme = "light";
    }
    localStorage.setItem("theme", theme);
    apply();
}

apply();
