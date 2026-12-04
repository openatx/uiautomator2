/*
 * The MIT License (MIT)
 * Copyright (c) 2015 xiaocong@gmail.com
 *
 * Permission is hereby granted, free of charge, to any person obtaining a copy
 * of this software and associated documentation files (the "Software"), to deal
 * in the Software without restriction, including without limitation the rights
 * to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
 * copies of the Software, and to permit persons to whom the Software is
 * furnished to do so, subject to the following conditions:
 *
 * The above copyright notice and this permission notice shall be included in all
 * copies or substantial portions of the Software.
 *
 * THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
 * EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
 * MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT.
 * IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM,
 * DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
 * OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE
 * OR OTHER DEALINGS IN THE SOFTWARE.
 */

package com.github.uiautomator2.stub;

import androidx.test.InstrumentationRegistry;
import androidx.test.uiautomator.UiDevice;

import com.googlecode.jsonrpc4j.JsonRpcServer;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileNotFoundException;
import java.io.IOException;
import java.io.InputStream;
import java.util.HashMap;
import java.util.Map;

import fi.iki.elonen.NanoHTTPD;
import uiautomator.InstrumentShellWrapper;

public class AutomatorHttpServer extends NanoHTTPD {

    public static final int DEFAULT_PORT = 9008;

    public AutomatorHttpServer(int port) {
        super(port);
    }

    private Map<String, JsonRpcServer> router = new HashMap<String, JsonRpcServer>();

    /**
     * ByteArrayOutputStream that exposes its internal buffer so that the response
     * does not need to be copied again with {@link ByteArrayOutputStream#toByteArray()}.
     */
    private static class BufferOutputStream extends ByteArrayOutputStream {
        byte[] buffer() {
            return buf;
        }
    }

    public void route(String uri, JsonRpcServer rpc) {
        router.put(uri, rpc);
    }

    /**
     * Read JSON-RPC bodies before NanoHTTPD sees them.
     * <p>
     * NanoHTTPD 2.3.1 copies every request body of 1KB or more to a file under
     * {@code java.io.tmpdir}. That directory used to be {@code /tmp} on Android,
     * which does not exist there, so the temp file could not be created and the
     * session thread died without a response ("Remote end closed connection").
     * The Python client escapes non-ASCII text, so ~302 Chinese characters were
     * already enough to cross that limit (issue #1037). JSON-RPC requests are
     * small and are parsed in memory anyway, so keep them in memory here.
     */
    @Override
    public Response serve(IHTTPSession session) {
        String uri = session.getUri();
        if (Method.POST.equals(session.getMethod()) && router.containsKey(uri)
                && session.getHeaders().containsKey("content-length")) {
            try {
                return serveJsonRpc(uri, new ByteArrayInputStream(readPostData(session)));
            } catch (IOException | NumberFormatException e) {
                Log.e("failed to read request body", e);
                return newFixedLengthResponse(Response.Status.BAD_REQUEST, MIME_PLAINTEXT, "Invalid http post data!");
            }
        }
        return super.serve(session);
    }

    private byte[] readPostData(IHTTPSession session) throws IOException {
        long remaining = Long.parseLong(session.getHeaders().get("content-length").trim());
        ByteArrayOutputStream body = new ByteArrayOutputStream();
        byte[] buffer = new byte[8192];
        InputStream in = session.getInputStream();
        while (remaining > 0) {
            int read = in.read(buffer, 0, (int) Math.min(buffer.length, remaining));
            if (read < 0) {
                break;
            }
            body.write(buffer, 0, read);
            remaining -= read;
        }
        return body.toByteArray();
    }

    private Response serveJsonRpc(String uri, InputStream is) {
        JsonRpcServer jsonRpcServer = router.get(uri);
        BufferOutputStream os = new BufferOutputStream();
        try {
            jsonRpcServer.handleRequest(is, os);
            int length = os.size();
            byte[] data = os.buffer();
            return newFixedLengthResponse(Response.Status.OK, "application/json",
                    new ByteArrayInputStream(data, 0, length), length);
        } catch (IOException e) {
            return newFixedLengthResponse(Response.Status.INTERNAL_ERROR, MIME_PLAINTEXT, "Internal Server Error!!!");
        }
    }

    @Override
    public Response serve(String uri, Method method,
                          Map<String, String> headers, Map<String, String> params,
                          Map<String, String> files) {
        Log.d(String.format("URI: %s, Method: %s, params, %s, files: %s", uri, method, params, files));

        if ("/stop".equals(uri)) {
            stop();
            return newFixedLengthResponse("Server stopped!!!");
        } else if ("/ping".equals(uri)) {
            return newFixedLengthResponse("pong");
        } else if ("/screenshot/0".equals(uri)) {
            float scale = 1.0f;
            if (params.containsKey("scale")) {
                try {
                    scale = Float.parseFloat(params.get("scale"));
                } catch (NumberFormatException e) {
                }
            }
            int quality = 100;
            if (params.containsKey("quality")) {
                try {
                    quality = Integer.parseInt(params.get("quality"));
                } catch (NumberFormatException e) {
                }
            }
            File f = new File(InstrumentShellWrapper.getInstance().getTargetContext().getFilesDir(), "screenshot.png");
            UiDevice.getInstance(null).takeScreenshot(f, scale, quality);

            try {
                return newChunkedResponse(Response.Status.OK, "image/png", new FileInputStream(f));
            } catch (FileNotFoundException e) {
                Log.e(e.getMessage());
                return newFixedLengthResponse(Response.Status.INTERNAL_ERROR, MIME_PLAINTEXT, "Internal Server Error!!!");
            }
        } else if (router.containsKey(uri)) {
            if (params.get("NanoHttpd.QUERY_STRING") != null)
                return serveJsonRpc(uri, new ByteArrayInputStream(params.get("NanoHttpd.QUERY_STRING").getBytes()));
            else if (files.get("postData") != null)
                return serveJsonRpc(uri, new ByteArrayInputStream(files.get("postData").getBytes()));
            else
                return newFixedLengthResponse(Response.Status.INTERNAL_ERROR, MIME_PLAINTEXT, "Invalid http post data!");
        } else
            return newFixedLengthResponse(Response.Status.NOT_FOUND, MIME_PLAINTEXT, "Not Found!!!");
    }

}
