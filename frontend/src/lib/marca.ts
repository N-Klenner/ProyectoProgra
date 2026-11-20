/** T99: nombre público de la aplicación. Los nombres internos (paquete `ideator`, rutas `/ideator`, variables
 *  IDEATOR_*, cookies `ideator_*`, base de datos) no cambian: nadie los ve y renombrarlos rompería el `.env`,
 *  la base local y los imports. La prueba `marca.test.ts` revisa que el nombre anterior no vuelva a aparecer en la interfaz. */
export const MARCA = "ThinkIT";
