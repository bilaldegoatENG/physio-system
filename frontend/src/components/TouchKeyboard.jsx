import { useEffect, useRef, useState } from "react";

const isEditable = (target) => {
  if (!(target instanceof HTMLElement) || target.matches(":disabled, [readonly]")) return false;
  if (target instanceof HTMLTextAreaElement) return true;
  return target instanceof HTMLInputElement && ["text", "email", "password", "search", "tel", "url", "number"].includes(target.type);
};

function writeValue(element, value, start, end, inputType, data) {
  const prototype = element instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(prototype, "value")?.set;
  setter?.call(element, value);
  try { element.setSelectionRange?.(start, end); } catch { /* Number inputs do not support selection ranges. */ }
  element.dispatchEvent(new InputEvent("input", { bubbles: true, inputType, data }));
}

export default function TouchKeyboard() {
  const [kioskMode] = useState(() => {
    const enabled = new URLSearchParams(window.location.search).get("kiosk") === "1";
    if (enabled) window.sessionStorage.setItem("kinopsis.kiosk", "1");
    return enabled || window.sessionStorage.getItem("kinopsis.kiosk") === "1";
  });
  const [activeField, setActiveField] = useState(null);
  const [shift, setShift] = useState(false);
  const pointerHandled = useRef(false);

  useEffect(() => {
    if (!kioskMode) return undefined;

    const onFocus = (event) => {
      const field = isEditable(event.target) ? event.target : null;
      setActiveField(field);
      if (field) {
        window.setTimeout(() => {
          const keyboardHeight = document.querySelector(".touch-keyboard")?.getBoundingClientRect().height ?? 220;
          const visibleHeight = window.innerHeight - keyboardHeight;
          const rect = field.getBoundingClientRect();
          if (rect.bottom > visibleHeight || rect.top < 0) {
            window.scrollBy({ top: rect.top - Math.max(8, (visibleHeight - rect.height) / 2), behavior: "smooth" });
          }
        }, 80);
      }
    };

    document.addEventListener("focusin", onFocus);
    return () => document.removeEventListener("focusin", onFocus);
  }, [kioskMode]);

  useEffect(() => {
    document.body.classList.toggle("touch-keyboard-open", Boolean(kioskMode && activeField));
    return () => document.body.classList.remove("touch-keyboard-open");
  }, [kioskMode, activeField]);

  if (!kioskMode || !activeField) return null;

  const insert = (text) => {
    if (!activeField?.isConnected) return;
    const element = activeField;
    const value = element.value ?? element.textContent ?? "";
    const start = element.selectionStart ?? value.length;
    const end = element.selectionEnd ?? start;
    const inserted = shift ? text.toUpperCase() : text;
    const next = value.slice(0, start) + inserted + value.slice(end);
    writeValue(element, next, start + inserted.length, start + inserted.length, "insertText", inserted);
    element.focus({ preventScroll: true });
    setShift(false);
  };

  const backspace = () => {
    if (!activeField?.isConnected) return;
    const element = activeField;
    const value = element.value ?? "";
    let start = element.selectionStart ?? value.length;
    let end = element.selectionEnd ?? start;
    if (start === end && start > 0) start -= 1;
    const next = value.slice(0, start) + value.slice(end);
    writeValue(element, next, start, start, "deleteContentBackward", null);
    element.focus({ preventScroll: true });
  };

  const press = (key) => {
    if (key === "shift") return setShift((value) => !value);
    if (key === "backspace") return backspace();
    if (key === "hide") {
      setActiveField(null);
      activeField.blur();
      return;
    }
    if (key === "enter") {
      if (activeField instanceof HTMLTextAreaElement) insert("\n");
      else activeField.form?.requestSubmit();
      return;
    }
    if (key === "space") return insert(" ");
    insert(key);
  };

  const keyButton = (key, label = shift && key.length === 1 ? key.toUpperCase() : key, extraClass = "") => (
    <button
      className={`touch-key ${extraClass}`}
      type="button"
      key={key}
      aria-label={key === "backspace" ? "Backspace" : key === "hide" ? "Hide keyboard" : key === "enter" ? "Enter" : label}
      onPointerDown={(event) => {
        event.preventDefault();
        pointerHandled.current = true;
        press(key);
      }}
      onClick={() => {
        if (pointerHandled.current) pointerHandled.current = false;
        else press(key);
      }}
    >
      {label}
    </button>
  );

  return (
    <section className="touch-keyboard" aria-label="On-screen keyboard" data-onscreen-keyboard>
      <div className="touch-keyboard-row">
        {[..."1234567890"].map((key) => keyButton(key))}
        {keyButton("backspace", "⌫", "touch-key-wide")}
      </div>
      <div className="touch-keyboard-row touch-keyboard-inset">
        {[..."qwertyuiop"].map((key) => keyButton(key))}
      </div>
      <div className="touch-keyboard-row touch-keyboard-inset-more">
        {[..."asdfghjkl"].map((key) => keyButton(key))}
      </div>
      <div className="touch-keyboard-row">
        {keyButton("shift", shift ? "⇧ On" : "⇧", "touch-key-wide")}
        {[..."zxcvbnm"].map((key) => keyButton(key))}
        {keyButton("-", "-")}
        {keyButton("_", "_")}
      </div>
      <div className="touch-keyboard-row">
        {keyButton("@", "@", "touch-key-wide")}
        {keyButton(".", ".")}
        {keyButton("space", "Space", "touch-key-space")}
        {keyButton("enter", "Enter", "touch-key-wide")}
        {keyButton("hide", "Hide", "touch-key-wide touch-key-hide")}
      </div>
    </section>
  );
}
