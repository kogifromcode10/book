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
    document.getElementById("text").style.fontSize = fontSize + "px";
    document.getElementById("text").style.lineHeight = "1.8";
    var body = document.getElementById("body");
    if (theme == "dark") {
        body.style.backgroundColor = "#222";
        body.style.color = "#ddd";
    } else if (theme == "sepia") {
        body.style.backgroundColor = "#f4ecd8";
        body.style.color = "#333";
    } else {
        body.style.backgroundColor = "white";
        body.style.color = "black";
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
