/* Hosted fixture only: one credential-free synthetic H.264 loopback mount. */
#include <gst/rtsp-server/rtsp-server.h>
#include <stdio.h>

int main(void)
{
    static const char *const elements[] = {"videotestsrc", "x264enc", "rtph264pay"};
    GstRTSPServer *server;
    GstRTSPMountPoints *mounts;
    GstRTSPMediaFactory *factory;
    GMainLoop *loop;
    guint source_id;
    gint port;
    unsigned int i;

    if (!gst_init_check(NULL, NULL, NULL)) return 2;
    for (i = 0; i < sizeof(elements) / sizeof(*elements); ++i)
    {
        GstElementFactory *element = gst_element_factory_find(elements[i]);

        if (!element) return 2;
        gst_object_unref(element);
    }
    server = gst_rtsp_server_new();
    gst_rtsp_server_set_address(server, "127.0.0.1");
    gst_rtsp_server_set_service(server, "0");
    factory = gst_rtsp_media_factory_new();
    gst_rtsp_media_factory_set_launch(factory,
            "( videotestsrc is-live=true pattern=ball ! "
            "video/x-raw,format=I420,width=160,height=96,framerate=10/1 ! "
            "x264enc tune=zerolatency speed-preset=ultrafast key-int-max=10 ! "
            "rtph264pay name=pay0 pt=96 config-interval=1 )");
    mounts = gst_rtsp_server_get_mount_points(server);
    gst_rtsp_mount_points_add_factory(mounts, "/live", factory);
    g_object_unref(mounts);
    source_id = gst_rtsp_server_attach(server, NULL);
    port = gst_rtsp_server_get_bound_port(server);
    if (!source_id || port <= 0 || port > 65535)
    {
        if (source_id) g_source_remove(source_id);
        g_object_unref(server);
        return 2;
    }
    printf("%d\n", port);
    fflush(stdout);
    loop = g_main_loop_new(NULL, FALSE);
    g_main_loop_run(loop);
    g_main_loop_unref(loop);
    g_source_remove(source_id);
    g_object_unref(server);
    return 0;
}
