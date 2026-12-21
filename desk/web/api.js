// The browser's only boundary. No SQL, process invocation, model credentials or paths.
const key = "desk-session";
if (/^#[\w-]{40,}$/.test(location.hash)) {
  sessionStorage.setItem(key, location.hash.slice(1));
  history.replaceState(null, "", location.pathname);
}

export async function request(operation, body) {
  let response;
  try {
    response = await fetch(`/api/${operation}`, {
      method: "POST", headers: {
        "Content-Type": "application/json",
        "X-Desk-Token": sessionStorage.getItem(key) || "",
      },
      body: JSON.stringify(body), credentials: "omit", cache: "no-store",
    });
  } catch {
    throw new Error("アプリに接続できません。起動したウィンドウを確認してください。");
  }
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "操作を完了できません。");
  return data;
}

export async function encodeFile({file, name, replaces}) {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let text = "";
  for (let n = 0; n < bytes.length; n += 16384) {
    text += String.fromCharCode(...bytes.subarray(n, n+16384));
  }
  return {name, data: btoa(text), replaces};
}

export function download(name, contents, type = "text/markdown") {
  const url = URL.createObjectURL(new Blob([contents], {type: type + ";charset=utf-8"}));
  const a = document.createElement("a");
  a.href = url;
  a.download = name.replace(/[\\/:*?"<>|]/g, "_");
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}
