
const LETTERS = /[^\p{L}\p{M} ]/gu;
const ALPHANUMERIC = /[^\p{L}\p{M}0-9 ]/gu;
const SCHOOL_ALLOWED = /[^\p{L}\p{M}0-9 _-]/gu;

export const cleanLettersOnly = (value: string): string =>
  value.replace(LETTERS, '');

export const cleanAlphaNumeric = (value: string): string =>
  value.replace(ALPHANUMERIC, '');

export const cleanSchoolName = (value: string): string =>
  value.replace(SCHOOL_ALLOWED, '');

export const isLettersOnly = (value: string): boolean =>
  /^[\p{L}\p{M}]+(?: +[\p{L}\p{M}]+)*$/u.test(value.trim());

export const isAlphaNumeric = (value: string): boolean =>
  /^[\p{L}\p{M}0-9]+(?: +[\p{L}\p{M}0-9]+)*$/u.test(value.trim());

export const isSchoolNameValid = (value: string): boolean =>
  /^[\p{L}][\p{L}\p{M}0-9]*(?:[ _-][\p{L}\p{M}0-9]+)*$/u.test(value.trim());
