import { useId, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";

interface Common { label: string; help?: string }

function Wrapper({ id, label, help, children }: Common & { id: string; children: ReactNode }) {
  return (
    <div className="space-y-1">
      <label htmlFor={id} className="block text-sm font-medium text-slate-800">{label}</label>
      {children}
      {help && <p id={`${id}-help`} className="text-xs text-slate-600">{help}</p>}
    </div>
  );
}

export function TextField({ label, help, ...props }: Common & InputHTMLAttributes<HTMLInputElement>) {
  const id = useId();
  return <Wrapper {...{ id, label, help }}><input id={id} aria-describedby={help && `${id}-help`} className="input" {...props} /></Wrapper>;
}
export function TextArea({ label, help, ...props }: Common & TextareaHTMLAttributes<HTMLTextAreaElement>) {
  const id = useId();
  return <Wrapper {...{ id, label, help }}><textarea id={id} aria-describedby={help && `${id}-help`} className="input" rows={3} {...props} /></Wrapper>;
}
export function SelectField({ label, help, children, ...props }: Common & SelectHTMLAttributes<HTMLSelectElement>) {
  const id = useId();
  return <Wrapper {...{ id, label, help }}><select id={id} aria-describedby={help && `${id}-help`} className="input" {...props}>{children}</select></Wrapper>;
}
export function CheckField({ label, help, ...props }: Common & InputHTMLAttributes<HTMLInputElement>) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="flex items-start gap-2 text-sm">
        <input id={id} type="checkbox" aria-describedby={help && `${id}-help`} className="mt-0.5 size-4 accent-blue-800" {...props} />
        {label}
      </label>
      {help && <p id={`${id}-help`} className="ml-6 text-xs text-slate-600">{help}</p>}
    </div>
  );
}
