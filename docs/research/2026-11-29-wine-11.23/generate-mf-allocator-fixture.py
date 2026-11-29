from pathlib import Path

base=Path("wine-clean-baseline-11.23/dlls/mf/tests/mf.c").read_text()
out=Path("wine-media-audit/allocator-fixture/dlls/mf/tests/mf.c")
f0=base.index("static void test_media_session_seek(void)")
f1=base.index("    /* Test a sample request with sample delivery",f0)
head=base[f0:f1]
head=head.replace("static void test_media_session_seek(void)","static void test_dot_allocator(BOOL audio, DWORD flags, BOOL expected)")
head="\n".join(line for line in head.split("\n") if "static const struct object_state_record" not in line and "compare_object_states" not in line)
head=head.replace("    CHECK_CALLED(test_transform_ProcessMessage_START_OF_STREAM);\n","")
head=head.replace("    LONGLONG time, duration;\n","").replace("    DWORD count;\n","    DWORD count, length;\n    IMFMediaBuffer *buffer;\n    BYTE *bytes;\n    unsigned int payload = 0;\n")
head=head.replace("    MFT_OUTPUT_STREAM_INFO output_stream_info = {0};","    MFT_OUTPUT_STREAM_INFO output_stream_info = {0};\n    struct test_transform *probe;")
head=head.replace("    IMFMediaType_SetGUID(type, &MF_MT_MAJOR_TYPE, &MFMediaType_Video);","    IMFMediaType_SetGUID(type, &MF_MT_MAJOR_TYPE, audio ? &MFMediaType_Audio : &MFMediaType_Video);")
head=head.replace("hr = IMFMediaType_SetGUID(type, &MF_MT_MAJOR_TYPE, &MFMediaType_Video);","hr = IMFMediaType_SetGUID(type, &MF_MT_MAJOR_TYPE, audio ? &MFMediaType_Audio : &MFMediaType_Video);")
head=head.replace("hr = IMFMediaType_SetGUID(type, &MF_MT_SUBTYPE, &MFVideoFormat_RGB32);","hr = IMFMediaType_SetGUID(type, &MF_MT_SUBTYPE, audio ? &MFAudioFormat_PCM : &MFVideoFormat_RGB32);")
head=head.replace("    test_transform_set_output_stream_info(mft, &output_stream_info);", """    output_stream_info.dwFlags = flags;
    output_stream_info.cbSize = 64;
    test_transform_set_output_stream_info(mft, &output_stream_info);
    probe = test_transform_from_IMFTransform(mft);
    probe->dot_allocator = TRUE;
    probe->dot_audio = audio;""")
tail='''    SET_EXPECT(test_media_stream_RequestSample);
    SET_EXPECT(test_transform_ProcessOutput);
    SET_EXPECT(test_transform_ProcessInput);
    SET_EXPECT(test_stream_sink_ProcessSample);
    hr = IMFStreamSink_QueueEvent(&media_sink->stream->IMFStreamSink_iface,
            MEStreamSinkRequestSample, &GUID_NULL, S_OK, &propvar);
    ok(hr == S_OK, "Unexpected queue result %#lx.\\n", hr);
    hr = WaitForSingleObject(media_sink->stream->sample_event, 1500);
    ok(hr == WAIT_OBJECT_0, "Sink did not get output: %#lx.\\n", hr);
    hr = IMFCollection_GetElementCount(media_sink->stream->samples, &count);
    ok(hr == S_OK && count == 1, "Unexpected sink sample count %lu.\\n", count);
    if (SUCCEEDED(hr) && count && SUCCEEDED(IMFCollection_GetElement(media_sink->stream->samples,0,(IUnknown **)&sample)))
    {
        if (SUCCEEDED(IMFSample_GetBufferByIndex(sample,0,&buffer)))
        {
            if (SUCCEEDED(IMFMediaBuffer_Lock(buffer,&bytes,NULL,&length)))
            {
                if (length) payload=bytes[0];
                IMFMediaBuffer_Unlock(buffer);
            }
            IMFMediaBuffer_Release(buffer);
        }
        IMFSample_Release(sample);
    }
    trace("DOT_ALLOC media=%s flags=%#lx seen=%ld caller=%ld payload=%02x\\n",
            audio ? "audio" : "video", flags, probe->dot_seen, probe->dot_caller, payload);
    ok(probe->dot_seen && probe->dot_caller == expected, "Unexpected caller sample %ld expected %d.\\n",
            probe->dot_caller, expected);
    ok(payload == ((audio && expected && (flags & MFT_OUTPUT_STREAM_CAN_PROVIDE_SAMPLES)) ? 0 : 0xa7),
            "Unexpected sink payload %02x.\\n", payload);

'''
end0=base.index("    IMFAsyncCallback_Release(callback);\n    IMFTransform_Release(mft);",f1)
end1=base.index("\nstatic void test_media_session_scrubbing",end0)
tail+=base[end0:end1].replace("    CLEAR_CALLED(test_transform_ProcessInput);","    CLEAR_CALLED(test_transform_ProcessMessage_START_OF_STREAM);\n    CLEAR_CALLED(test_transform_ProcessInput);")
a=base.index("struct test_transform\n{")+len("struct test_transform\n{")
base=base[:a]+'''
    BOOL dot_allocator, dot_audio;
    LONG dot_seen, dot_caller;
'''+base[a:]
a=base.index("            data->pSample = transform->output;",base.index("static HRESULT WINAPI test_transform_ProcessOutput"))
b=base.index("            hr = S_OK;",a)
base=base[:a]+'''            if (!transform->dot_allocator)
            {
                data->pSample = transform->output;
            }
            else
            {
                IMFMediaBuffer *buffer = NULL;
                BOOL caller = !!data->pSample;
                LONGLONG t;
                BYTE *bytes;
                DWORD max;
                if (!caller)
                {
                    MFCreateSample(&data->pSample);
                    if (SUCCEEDED(MFCreateMemoryBuffer(64,&buffer)))
                    {
                        IMFSample_AddBuffer(data->pSample,buffer);
                        IMFMediaBuffer_Release(buffer);
                    }
                }
                if (SUCCEEDED(IMFSample_GetSampleTime(transform->output,&t))) IMFSample_SetSampleTime(data->pSample,t);
                if (SUCCEEDED(IMFSample_GetSampleDuration(transform->output,&t))) IMFSample_SetSampleDuration(data->pSample,t);
                if (!(transform->dot_audio && caller &&
                      (transform->output_stream_info->dwFlags & MFT_OUTPUT_STREAM_CAN_PROVIDE_SAMPLES))
                    && SUCCEEDED(IMFSample_GetBufferByIndex(data->pSample,0,&buffer)))
                {
                    if (SUCCEEDED(IMFMediaBuffer_Lock(buffer,&bytes,&max,NULL)))
                    {
                        if (max) bytes[0]=0xa7;
                        IMFMediaBuffer_Unlock(buffer);
                        if (max) IMFMediaBuffer_SetCurrentLength(buffer,1);
                    }
                    IMFMediaBuffer_Release(buffer);
                }
                InterlockedExchange(&transform->dot_caller,caller);
                InterlockedIncrement(&transform->dot_seen);
                IMFSample_Release(transform->output);
            }
            transform->output = NULL;
'''+base[b:]
a=base.index("START_TEST(mf)")
base=base[:a]+head+tail+"\n"+base[a:]
a=base.index("    init_functions();",base.index("START_TEST(mf)"))+len("    init_functions();")
base=base[:a]+'''

    {
        char policy[16] = {0};
        if (GetEnvironmentVariableA("WINE_MF_ALLOC_POLICY", policy, sizeof(policy)))
        {
            BOOL old = !strcmp(policy,"old");
            BOOL split = !strcmp(policy,"split");
            test_dot_allocator(TRUE, MFT_OUTPUT_STREAM_CAN_PROVIDE_SAMPLES, old);
            test_dot_allocator(FALSE, MFT_OUTPUT_STREAM_CAN_PROVIDE_SAMPLES, old || split);
            test_dot_allocator(TRUE, MFT_OUTPUT_STREAM_PROVIDES_SAMPLES, FALSE);
            test_dot_allocator(FALSE, MFT_OUTPUT_STREAM_PROVIDES_SAMPLES, FALSE);
            test_dot_allocator(TRUE, 0, TRUE);
            test_dot_allocator(FALSE, 0, TRUE);
            return;
        }
    }
'''+base[a:]
out.write_text(base)
