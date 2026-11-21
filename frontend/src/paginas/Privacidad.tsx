import { Link } from "react-router-dom";
import { Marca } from "../componentes/Marca";

/**
 * T91: política de privacidad pública (sin sesión). Google la exige para publicar el
 * inicio de sesión con Google en producción. Cada afirmación sale del código real:
 * - modelos.py: usuario (email, nombre, password_hash Argon2), identidad externa (proveedor + subject).
 * - sso_google.py: alcances "openid email profile"; se usan email, email_verified y name.
 * - seguridad.py / rutas/sso.py: cookies ideator_sesion (httpOnly, 8 h) e ideator_oauth (10 min).
 * - estado_ideator.py: a la IA va el contenido del proyecto, no el email ni la contraseña.
 * - servicios/proyectos.py: eliminar un proyecto borra en cascada todo lo suyo.
 * Si alguno de esos puntos cambia, hay que actualizar esta página y su fecha.
 */
export const CONTACTO_PRIVACIDAD = "nicoklennerd@gmail.com";
export const ACTUALIZADA = "21 de noviembre de 2026";

export function Privacidad() {
  return (
    <main className="privacidad">
      <header className="privacidad-cabecera">
        <Marca a="/login" />
      </header>

      <article className="privacidad-texto">
        <h1>Política de privacidad</h1>
        <p className="secundario pequeno">Última actualización: {ACTUALIZADA}</p>

        <p>
          ThinkIT es un proyecto académico del ramo Programación Profesional (TICS 420) de la Universidad Adolfo Ibáñez. No
          es un servicio comercial. Esta página explica qué datos guarda la aplicación, para qué los usa y cómo pedir que se
          borren.
        </p>

        <h2>Qué datos guardamos</h2>
        <ul>
          <li>
            <strong>Verificación del correo:</strong> si pides verificar tu correo, te enviamos un código de 6 dígitos.
            Guardamos solo su hash, vence en 15 minutos y se borra al usarlo.
          </li>
          <li>
            <strong>Tu cuenta:</strong> tu correo y tu nombre. Si creas una contraseña, se guarda solo su hash (Argon2),
            nunca la contraseña en sí.
          </li>
          <li>
            <strong>Si entras con Google:</strong> pedimos solo los permisos básicos (<em>openid</em>, <em>email</em> y{" "}
            <em>profile</em>). De ellos guardamos tu correo, tu nombre y el identificador de tu cuenta de Google, que sirve
            para reconocerte la próxima vez. No guardamos tu foto ni accedemos a Gmail, Drive, tus contactos ni ningún otro
            servicio de Google.
          </li>
          <li>
            <strong>Tus proyectos:</strong> el nombre y la idea inicial, la conversación con la IA, las preguntas y tus
            respuestas, lo definido en cada etapa y los documentos generados. También los miembros de cada proyecto, sus
            roles y los correos invitados a unirse (la invitación aparece al entrar; para verla hay que verificar el correo).
            Los correos de las personas invitadas solo los ve completos el owner del proyecto.
          </li>
          <li>
            <strong>Historial de cambios:</strong> quién hizo cada cambio en un proyecto y cuándo, para que el equipo pueda
            revisarlo.
          </li>
          <li>
            <strong>Cookies:</strong> una cookie de sesión que te mantiene conectado hasta 8 horas y, solo mientras entras
            con Google, una cookie temporal de 10 minutos para validar el inicio de sesión. No usamos cookies de publicidad
            ni de analítica.
          </li>
        </ul>

        <h2>Para qué los usamos</h2>
        <p>
          Solo para que la aplicación funcione: iniciar tu sesión, mostrar cada proyecto a sus miembros, generar las
          preguntas y los documentos, y llevar el historial de cambios. No los usamos para publicidad ni para crear perfiles.
        </p>

        <h2>La inteligencia artificial</h2>
        <p>
          Para generar cada respuesta, ThinkIT envía al modelo de IA el contenido del proyecto: su nombre, la idea, la
          conversación de la etapa, las preguntas y respuestas y lo ya definido. Tu correo y tu contraseña no se envían. El
          modelo puede ser uno que corre en el computador del equipo (LM Studio) o Claude, de Anthropic, a través de su API.
          Por eso te recomendamos no escribir datos personales o sensibles dentro de un proyecto.
        </p>

        <h2>Con quién se comparten</h2>
        <p>
          No vendemos ni compartimos tus datos con nadie. Un proyecto solo lo ven las personas que su dueño invita a participar. Aparte
          del proveedor de IA, la aplicación se publica en Vercel y la conexión con el servidor pasa por Cloudflare. Esos
          servicios transportan el tráfico y pueden registrar datos técnicos, como la dirección IP, según sus propias
          políticas. La aplicación no guarda tu dirección IP.
        </p>

        <h2>Dónde y cuánto tiempo</h2>
        <p>
          Los datos se guardan en la base de datos del proyecto mientras tu cuenta exista. Como es un proyecto académico, la
          base de datos puede borrarse por completo cuando termine el ramo. Si cambia dónde se aloja la aplicación,
          actualizaremos esta página.
        </p>

        <h2>Cómo borrar tus datos</h2>
        <ul>
          <li>
            El dueño de un proyecto puede eliminarlo desde la lista de proyectos. Se borran su conversación, sus preguntas,
            sus documentos, sus miembros y su historial; solo queda anotado que se eliminó y su nombre.
          </li>
          <li>
            Para borrar tu cuenta y todos tus datos, escribe a{" "}
            <a href={`mailto:${CONTACTO_PRIVACIDAD}?subject=ThinkIT%3A%20borrar%20mi%20cuenta`}>{CONTACTO_PRIVACIDAD}</a>{" "}
            desde el correo de tu cuenta. Lo hacemos en un plazo de 30 días y te avisamos por correo.
          </li>
          <li>
            Si entraste con Google, también puedes quitarle el acceso a ThinkIT en{" "}
            <a href="https://myaccount.google.com/permissions" target="_blank" rel="noreferrer">
              la configuración de tu cuenta de Google
            </a>
            .
          </li>
        </ul>

        <h2>Contacto</h2>
        <p>
          Para cualquier duda sobre tus datos, escribe a{" "}
          <a href={`mailto:${CONTACTO_PRIVACIDAD}`}>{CONTACTO_PRIVACIDAD}</a>.
        </p>

        <p className="privacidad-volver">
          <Link to="/login">Volver al inicio de sesión</Link>
        </p>
      </article>
    </main>
  );
}
