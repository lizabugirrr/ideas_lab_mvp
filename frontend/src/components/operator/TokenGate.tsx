"use client";

import { useState } from "react";
import { setOperatorToken } from "@/lib/api";
import { Button, Card, Field, inputCls } from "../ui";

export function TokenGate({ onDone }: { onDone: () => void }) {
  const [token, setToken] = useState("");
  return (
    <div className="mx-auto max-w-sm">
      <Card title="Вхід оператора">
        <form
          className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            setOperatorToken(token);
            onDone();
          }}
        >
          <Field label="Токен оператора" hint="Задається змінною LASER_OPERATOR_TOKEN на сервері">
            <input className={inputCls} type="password" value={token} onChange={(e) => setToken(e.target.value)} />
          </Field>
          <Button type="submit" variant="primary">Увійти</Button>
        </form>
      </Card>
    </div>
  );
}
