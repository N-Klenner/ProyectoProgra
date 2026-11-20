import { Link } from "react-router-dom";

/** Logo de ThinkIT (T99): ícono + «Think» en peso medio e «IT» en negrita con el color principal. */
export function Marca({ a }: { a?: string }) {
  const contenido = (
    <>
      <img src="/icono.svg" alt="" />
      <span>
        Think<b>IT</b>
      </span>
    </>
  );
  return a ? (
    <Link to={a} className="marca">
      {contenido}
    </Link>
  ) : (
    <span className="marca">{contenido}</span>
  );
}
