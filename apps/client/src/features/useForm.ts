// Small form state: values, errors shown after a field is left (blur) or on submit, and the
// server's per-field errors mapped back onto their fields.
import { useCallback, useState } from "react";

type Validator = (value: string) => string | undefined;

export interface Form<K extends string> {
  values: Record<K, string>;
  errors: Partial<Record<K, string>>;
  setValue: (key: K, value: string) => void;
  blur: (key: K) => void;
  /** Checks every field; true when the form can be sent. */
  validateAll: () => boolean;
  /** Errors from a 422 (keys as the API names the fields). */
  setServerErrors: (fields: Record<string, string>, map?: Partial<Record<string, K>>) => void;
  setError: (key: K, message: string | undefined) => void;
  dirty: boolean;
}

export function useForm<K extends string>(initial: Record<K, string>, validators: Partial<Record<K, Validator>>): Form<K> {
  const [values, setValues] = useState(initial);
  const [errors, setErrors] = useState<Partial<Record<K, string>>>({});
  const [touched, setTouched] = useState<Partial<Record<K, boolean>>>({});

  const check = useCallback((key: K, value: string) => validators[key]?.(value), [validators]);

  const setValue = useCallback(
    (key: K, value: string) => {
      setValues((current) => ({ ...current, [key]: value }));
      setErrors((current) => ({ ...current, [key]: touched[key] ? check(key, value) : undefined }));
    },
    [check, touched],
  );

  const blur = useCallback(
    (key: K) => {
      setTouched((current) => ({ ...current, [key]: true }));
      setErrors((current) => ({ ...current, [key]: check(key, values[key]) }));
    },
    [check, values],
  );

  const validateAll = useCallback(() => {
    const next: Partial<Record<K, string>> = {};
    const allTouched: Partial<Record<K, boolean>> = {};
    let ok = true;
    for (const key of Object.keys(values) as K[]) {
      allTouched[key] = true;
      const message = check(key, values[key]);
      if (message) {
        next[key] = message;
        ok = false;
      }
    }
    setTouched(allTouched);
    setErrors(next);
    return ok;
  }, [check, values]);

  const setServerErrors = useCallback((fields: Record<string, string>, map: Partial<Record<string, K>> = {}) => {
    const next: Partial<Record<K, string>> = {};
    for (const [field, message] of Object.entries(fields)) {
      const key = map[field] ?? (field as K);
      next[key] = message;
    }
    setErrors((current) => ({ ...current, ...next }));
  }, []);

  const setError = useCallback((key: K, message: string | undefined) => {
    setErrors((current) => ({ ...current, [key]: message }));
  }, []);

  const dirty = (Object.keys(values) as K[]).some((key) => values[key] !== initial[key]);

  return { values, errors, setValue, blur, validateAll, setServerErrors, setError, dirty };
}
