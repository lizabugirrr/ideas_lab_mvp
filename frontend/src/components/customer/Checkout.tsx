"use client";

import { useState } from "react";
import { Button, ErrorBox, Field, Spinner, inputCls } from "../ui";

export function Checkout({
  disabled,
  onSubmit,
}: {
  disabled: boolean;
  onSubmit: (c: { name: string; contact: string; comment: string }) => Promise<void>;
}) {
  const [name, setName] = useState("");
  const [contact, setContact] = useState("");
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <form
      className="space-y-3"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        try {
          await onSubmit({ name, contact, comment });
        } catch (err) {
          setError(err instanceof Error ? err.message : String(err));
        } finally {
          setBusy(false);
        }
      }}
    >
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field label="Ім'я або компанія">
          <input className={inputCls} value={name} onChange={(e) => setName(e.target.value)} required />
        </Field>
        <Field label="Телефон або email">
          <input className={inputCls} value={contact} onChange={(e) => setContact(e.target.value)} required />
        </Field>
      </div>
      <Field label="Коментар для майстра (необов'язково)">
        <textarea className={inputCls} rows={2} value={comment} onChange={(e) => setComment(e.target.value)} />
      </Field>
      {error && <ErrorBox>{error}</ErrorBox>}
      <Button type="submit" variant="primary" className="w-full" disabled={disabled || busy}>
        {busy && <Spinner className="border-slate-500 border-t-white" />}
        Оформити замовлення
      </Button>
    </form>
  );
}
