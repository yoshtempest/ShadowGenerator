let lockCount = 0;
let savedOverflow = '';

/**
 * Trava a rolagem do body com contagem de referência, para que diálogos sobrepostos
 * (ex.: confirmação aberta sobre o lightbox) restaurem o estado correto ao fechar.
 */
export function lockBodyScroll(): () => void {
  if (lockCount === 0) {
    savedOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
  }
  lockCount += 1;

  let released = false;
  return () => {
    if (released) return;
    released = true;
    lockCount -= 1;
    if (lockCount === 0) {
      document.body.style.overflow = savedOverflow;
    }
  };
}
