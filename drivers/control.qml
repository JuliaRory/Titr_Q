import QtQuick 2.5
import Resonance 3.0
import QtQuick.Controls

ApplicationWindow {
    Component.onCompleted: ResonanceApp.setServiceName("Resonance-control")

    Parameters {
        Stream {
            id: control_message
            name: "controlSignal"
            label: "controlSignal"
        }
    }

    MessageSender {
        id: status_sender
        name: "controlStatus"
        enabled: true
    }

    MessageReceiver {
        sourceInfo: control_message.desiredStream
        onMessage: {
            var msg = JSON.parse(text)
            var service = ResonanceApp.getService(msg.service)
            if (msg.type === "check") {
                status_sender.sendMessage(JSON.stringify({
                    type: "service_status", service: msg.service,
                    request_id: msg.request_id, available: !!service
                }))
                return
            }
            if (!service) {
                print("Service unavailable: " + msg.service)
                return
            }
            if (msg.type === "parameter") {
                service.sendParameter(msg.param || msg.parameter, msg.value)
            } else if (msg.type === "command") {
                service.sendTransition(msg.command)
            }
        }
    }
}
